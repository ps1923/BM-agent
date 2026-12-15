package com.bmhs.online;

import com.bmhs.auth.AuthModels.AuthenticatedUser;
import com.bmhs.online.template.OnlineTemplateModels.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.beans.factory.annotation.Value;
import static com.bmhs.online.OnlineStore.*;
import static com.bmhs.online.OnlineAccessService.*;
import static com.bmhs.online.OnlineModels.*;

@Service
public class OnlineProjectService {
    private final OnlineStore db;
    private final OnlineAccessService access;
    private final OnlinePublicationService publications;
    private final OnlineRecheckService rechecks;
    private final int maxSeconds;
    public OnlineProjectService(OnlineStore db,OnlineAccessService access,OnlinePublicationService publications,
            OnlineRecheckService rechecks,@Value("${online.judge.max-seconds:180}") int maxSeconds) {
        this.db=db; this.access=access; this.publications=publications; this.rechecks=rechecks;
        this.maxSeconds=Math.max(30,maxSeconds);
    }
    @Transactional
    public long open(AuthenticatedUser u,long publicationId) {
        var p=access.studentPublication(u,publicationId);
        // The unique key serializes concurrent first opens. Only the winner initializes files.
        db.update("""
            INSERT INTO online_projects(publication_id,student_id) VALUES (?,?)
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
            """,publicationId,u.id());
        var project=db.one("SELECT * FROM online_projects WHERE publication_id=? AND student_id=? FOR UPDATE",
                publicationId,u.id());
        long id=id(project,"id");
        if(db.one("SELECT project_id FROM online_project_files WHERE project_id=? LIMIT 1",id)==null) {
            Template t=publications.loadTemplate(id(p,"template_version_id"));
            t.files().forEach((path,content)->db.update("""
                INSERT INTO online_project_files(project_id,relative_path,content,content_hash) VALUES (?,?,?,?)
                """,id,path,content,hash(content)));
            for(Node n:t.manifest().nodes()) db.update(
                "INSERT INTO online_node_progress(project_id,node_key) VALUES (?,?)",id,n.key());
        }
        return id;
    }
    public Template template(Map<String,Object> project) {
        var pub=access.publication(id(project,"publication_id"));
        return publications.loadTemplate(id(pub,"template_version_id"));
    }
    public Node node(Template t,String key) {
        return t.manifest().nodes().stream().filter(n->n.key().equals(key)).findFirst().orElseThrow(OnlineAccessService::missing);
    }
    public Map<String,String> files(long project) {
        Map<String,String> files=new LinkedHashMap<>();
        db.rows("SELECT relative_path,content FROM online_project_files WHERE project_id=? ORDER BY relative_path",project)
                .forEach(r->files.put((String)r.get("relative_path"),(String)r.get("content")));
        return files;
    }
    public List<String> scope(Template t,String key) {
        var ordered=new LinkedHashSet<String>();
        collect(t,key,ordered,new HashSet<>());
        return List.copyOf(ordered);
    }
    private void collect(Template t,String k,Set<String> result,Set<String> visiting) {
        if(result.contains(k)) return;
        if(!visiting.add(k)) throw invalid("依赖存在环");
        for(String d:node(t,k).prerequisiteKeys()) collect(t,d,result,visiting);
        visiting.remove(k); result.add(k);
    }
    public Map<String,Object> view(AuthenticatedUser u,long projectId) {
        var p=access.project(u,projectId); rechecks.expireProject(projectId); var t=template(p);
        var nodes=new ArrayList<Map<String,Object>>();
        for(Node n:t.manifest().nodes()) {
            var progress=db.one("SELECT * FROM online_node_progress WHERE project_id=? AND node_key=?",projectId,n.key());
            var jobNode=db.one("""
                SELECT summary,blocked_by FROM online_job_nodes jn JOIN online_jobs j ON j.id=jn.job_id
                WHERE j.project_id=? AND jn.node_key=? ORDER BY j.id DESC LIMIT 1""",projectId,n.key());
            var cases=db.rows("""
                SELECT input_json FROM online_test_cases WHERE publication_id=? AND node_key=? AND visibility='public' ORDER BY id
                """,id(p,"publication_id"),n.key()).stream().map(r->db.gson.fromJson(
                    String.valueOf(r.get("input_json")),Object.class)).toList();
            nodes.add(map("key",n.key(),"parentKey",n.parentKey(),"prerequisiteKeys",n.prerequisiteKeys(),
                "entry",n.entry(),"file",n.file(),"title",n.title(),"task",n.task(),"concept",n.concept(),
                "publicInputs",cases,"status",progress.get("status"),"scope",scope(t,n.key()),
                "affectedBy",t.manifest().nodes().stream().filter(other->!other.key().equals(n.key())
                        && scope(t,other.key()).contains(n.key())).map(Node::key).toList(),
                "blockedBy",jobNode==null?List.of():jsonList(jobNode.get("blocked_by")),
                "validatedVersion",progress.get("validated_snapshot_id")==null?null:snapshotVersion(id(progress,"validated_snapshot_id"))));
        }
        var pub=access.publication(id(p,"publication_id"));
        boolean completed=nodes.stream().allMatch(n->"passed".equals(n.get("status")));
        Long active=rechecks.activeJob(projectId);
        var retry=db.one("""
            SELECT j.id FROM online_jobs j WHERE j.project_id=? AND j.kind IN ('submit','recheck','retry')
              AND j.status='system_error' AND j.snapshot_id=(SELECT id FROM online_snapshots WHERE project_id=? AND version_no=?)
              AND NOT EXISTS (SELECT 1 FROM online_jobs child WHERE child.source_job_id=j.id)
            ORDER BY j.id DESC LIMIT 1""",projectId,projectId,p.get("version_no"));
        var affected=nodes.stream().filter(n->"recheck_required".equals(n.get("status"))).map(n->n.get("key")).toList();
        return map("projectId",projectId,"publicationId",p.get("publication_id"),"version",p.get("version_no"),
            "title",pub.get("title"),"requirements",pub.get("requirements"),"status",pub.get("status"),
            "completed",completed,"deadline",pub.get("deadline"),"files",files(projectId),"nodes",nodes,
            "activeJobId",active,"submitLocked",active!=null,"recheck",map("affectedKeys",affected,
                "canStart",!affected.isEmpty()&&active==null,"action",affected.isEmpty()?null:"continue"),
            "retryJobId",retry==null?null:id(retry,"id"));
    }
    public Map<String,Object> tree(AuthenticatedUser u,long publicationId) {
        var p=access.publication(publicationId);
        Long projectId=null;
        if("teacher".equals(u.role())) access.teacher(u,id(p,"course_id"));
        else {
            access.studentPublication(u,publicationId);
            var project=db.one("SELECT id FROM online_projects WHERE publication_id=? AND student_id=?",publicationId,u.id());
            if(project!=null) projectId=id(project,"id");
        }
        var t=publications.loadTemplate(id(p,"template_version_id"));
        var nodes=new ArrayList<Map<String,Object>>();
        for(Node n:t.manifest().nodes()) {
            var progress=projectId==null?null:db.one(
                    "SELECT status FROM online_node_progress WHERE project_id=? AND node_key=?",projectId,n.key());
            nodes.add(map("key",n.key(),"parentKey",n.parentKey(),"prerequisiteKeys",n.prerequisiteKeys(),
                    "title",n.title(),"file",n.file(),"status",progress==null?"not_started":progress.get("status"),
                    "blockedBy",projectId==null?List.of():latestBlockers(projectId,n.key())));
        }
        if(projectId==null) return map("publicationId",publicationId,"projectId",null,"title",p.get("title"),"nodes",nodes);
        var state=view(u,projectId);
        return map("publicationId",publicationId,"projectId",projectId,"title",p.get("title"),"nodes",nodes,
                "version",state.get("version"),"completed",state.get("completed"),"activeJobId",state.get("activeJobId"),
                "submitLocked",state.get("submitLocked"),"recheck",state.get("recheck"),"retryJobId",state.get("retryJobId"));
    }
    private Object latestBlockers(long project,String key) {
        var row=db.one("SELECT blocked_by FROM online_job_nodes n JOIN online_jobs j ON j.id=n.job_id WHERE j.project_id=? AND n.node_key=? ORDER BY j.id DESC LIMIT 1",project,key);
        return row==null?List.of():jsonList(row.get("blocked_by"));
    }
    private void fileAllowed(Node n,String path,String content) {
        if(!n.file().equals(path)) throw forbidden();
        if(content==null || content.length()>100000 || content.indexOf('\0')>=0) throw invalid("文件内容无效");
    }
    private Object jsonList(Object value) {
        if(value==null) return List.of();
        try { return db.gson.fromJson(String.valueOf(value),List.class); } catch(Exception e) { return List.of(); }
    }
    private Object snapshotVersion(long snapshot) {
        var row=db.one("SELECT version_no FROM online_snapshots WHERE id=?",snapshot);
        return row==null?null:row.get("version_no");
    }
    @Transactional
    public Map<String,Object> submit(AuthenticatedUser u,long projectId,String key,SaveRequest r) {
        access.project(u,projectId);
        var p=db.one("SELECT * FROM online_projects WHERE id=? FOR UPDATE",projectId);
        rechecks.expireProject(projectId);
        var pub=access.publication(id(p,"publication_id")); var t=template(p); Node n=node(t,key);
        fileAllowed(n,r.filePath(),r.content());
        try { UUID.fromString(r.clientRequestId()); } catch(Exception e) { throw invalid("请求编号须为 UUID"); }
        String requestHash=hash(key+"\n"+r.baseVersion()+"\n"+r.filePath()+"\n"+r.content());
        var existing=db.one("SELECT id,version_no,request_hash FROM online_snapshots WHERE project_id=? AND request_id=?",
                projectId,r.clientRequestId());
        if(existing!=null) {
            if(!requestHash.equals(existing.get("request_hash"))) throw conflict("ONLINE_REQUEST_REUSED","请求编号已用于不同内容");
            var job=db.one("SELECT id,status FROM online_jobs WHERE snapshot_id=? AND kind='submit'",id(existing,"id"));
            return receipt(projectId,id(existing,"id"),id(existing,"version_no"),key,id(job,"id"),job.get("status"));
        }
        if(rechecks.activeJob(projectId)!=null) throw conflict("ONLINE_RECHECK_ACTIVE","当前项目有验收任务正在执行");
        access.writable(pub);
        if(id(p,"version_no")!=r.baseVersion()) throw conflict("ONLINE_VERSION_CHANGED","项目版本已变化，请合并后重试");
        var files=files(projectId);
        if(!files.containsKey(n.file())) throw invalid("项目文件不存在");
        boolean changed=!Objects.equals(files.get(n.file()),r.content());
        files.put(n.file(),r.content());
        int version=r.baseVersion()+1;
        db.update("UPDATE online_project_files SET content=?,content_hash=? WHERE project_id=? AND relative_path=?",
            r.content(),hash(r.content()),projectId,n.file());
        db.update("UPDATE online_projects SET version_no=? WHERE id=?",version,projectId);
        long snapshot=db.insert("""
            INSERT INTO online_snapshots(project_id,version_no,node_key,request_id,request_hash,parameters)
            VALUES (?,?,?,?,?,?)
            """,projectId,version,key,r.clientRequestId(),requestHash,"{}");
        files.forEach((path,content)->db.update("""
            INSERT INTO online_snapshot_files(snapshot_id,relative_path,content,content_hash) VALUES (?,?,?,?)
            """,snapshot,path,content,hash(content)));
        if(changed) for(Node other:t.manifest().nodes()) {
            if(!other.key().equals(key) && scope(t,other.key()).contains(key))
                db.update("""
                    UPDATE online_node_progress SET status='recheck_required',validated_snapshot_id=NULL,dependency_hash=NULL
                    WHERE project_id=? AND node_key=? AND status IN ('passed','recheck_required')
                      AND last_passed_snapshot_id IS NOT NULL
                    """,projectId,other.key());
        }
        db.update("""
            UPDATE online_node_progress SET status=IF(status='failed','failed','queued'),latest_snapshot_id=?,validated_snapshot_id=NULL,dependency_hash=NULL
            WHERE project_id=? AND node_key=?
            """,snapshot,projectId,key);
        var dependencyScope=scope(t,key);
        var targets=new ArrayList<String>();
        for(String candidate:dependencyScope) {
            if(candidate.equals(key)) { targets.add(candidate); continue; }
            var prior=db.one("SELECT status,last_passed_snapshot_id FROM online_node_progress WHERE project_id=? AND node_key=?",
                    projectId,candidate);
            // Re-test stale prior passes. Never manufacture a first pass or erase an actual failure
            // merely because a downstream node was submitted.
            if(prior!=null && "recheck_required".equals(prior.get("status")) && prior.get("last_passed_snapshot_id")!=null)
                targets.add(candidate);
        }
        long job=db.insert("""
            INSERT INTO online_jobs(project_id,snapshot_id,node_key,kind,request_id,request_hash,deadline_at,payload)
            VALUES (?,?,?,'submit',?,?,DATE_ADD(UTC_TIMESTAMP(6),INTERVAL ? SECOND),?)
            """,projectId,snapshot,key,r.clientRequestId(),requestHash,maxSeconds,db.json(map("targetKeys",targets,"scope",dependencyScope,"version",version)));
        int order=0; for(String target:targets) db.update("""
            INSERT INTO online_job_nodes(job_id,node_key,execution_order,is_target,status) VALUES (?,?,?,?, 'queued')
            """,job,target,order++,true);
        var affected=t.manifest().nodes().stream().filter(other->!other.key().equals(key)&&scope(t,other.key()).contains(key))
                .filter(other->{var pr=db.one("SELECT status,last_passed_snapshot_id FROM online_node_progress WHERE project_id=? AND node_key=?",projectId,other.key());
                    return pr!=null&&"recheck_required".equals(pr.get("status"))&&pr.get("last_passed_snapshot_id")!=null;})
                .map(Node::key).toList();
        return map("projectId",projectId,"snapshotId",snapshot,"version",version,"nodeKey",key,"jobId",job,
                "status","queued","affectedKeys",affected);
    }
    private Map<String,Object> receipt(long p,long s,long v,String key,long job,Object status) {
        return map("projectId",p,"snapshotId",s,"version",v,"nodeKey",key,"jobId",job,"status",status);
    }
    @Transactional
    public Map<String,Object> run(AuthenticatedUser u,long projectId,String key,RunRequest r) {
        var p=access.project(u,projectId); var t=template(p); var n=node(t,key);
        fileAllowed(n,r.filePath(),r.content());
        if(r.args()!=null) publications.validateInput(key,r.args());
        var files=files(projectId); files.put(n.file(),r.content());
        var payload=map("files",files,"args",r.args());
        long job=db.insert("INSERT INTO online_jobs(project_id,node_key,kind,payload) VALUES (?,?,'run',?)",
                projectId,key,db.json(payload));
        return map("jobId",job,"status","queued");
    }
    public List<Map<String,Object>> history(AuthenticatedUser u,long projectId) {
        access.project(u,projectId);
        var rows=db.rows("""
            SELECT s.id,s.version_no AS version,s.node_key,s.parameters,s.created_at,j.id AS job_id,j.status
            FROM online_snapshots s LEFT JOIN online_jobs j ON j.snapshot_id=s.id AND j.kind='submit'
            WHERE s.project_id=? ORDER BY s.version_no DESC
            """,projectId);
        for(var row:rows) row.put("attempts",attempts(id(row,"id")));
        return rows;
    }
    public Map<String,Object> snapshot(AuthenticatedUser u,long snapshotId) {
        var s=db.one("SELECT * FROM online_snapshots WHERE id=?",snapshotId);
        if(s==null) throw missing();
        access.project(u,id(s,"project_id"));
        Map<String,String> files=new LinkedHashMap<>();
        db.rows("SELECT relative_path,content FROM online_snapshot_files WHERE snapshot_id=?",snapshotId)
            .forEach(r->files.put((String)r.get("relative_path"),(String)r.get("content")));
        var j=db.one("SELECT id FROM online_jobs WHERE snapshot_id=? AND kind='submit'",snapshotId);
        return map("id",snapshotId,"version",s.get("version_no"),"nodeKey",s.get("node_key"),"files",files,
                "parameters",db.gson.fromJson(String.valueOf(s.get("parameters")),Object.class),
                "job",j==null?null:job(u,id(j,"id")),"attempts",attempts(snapshotId));
    }
    private List<Map<String,Object>> attempts(long snapshotId) {
        var jobs=db.rows("SELECT id,kind,status,source_job_id,created_at,finished_at FROM online_jobs WHERE snapshot_id=? AND kind IN ('submit','recheck','retry') ORDER BY id",snapshotId);
        for(var attempt:jobs) attempt.put("nodeResults",db.rows("SELECT node_key,status,executed,blocked_by,summary FROM online_job_nodes WHERE job_id=? ORDER BY execution_order",id(attempt,"id")));
        return jobs;
    }
    public Map<String,Object> job(AuthenticatedUser u,long jobId) {
        var j=db.one("SELECT id,project_id,node_key,kind,status,result,snapshot_id,source_job_id,payload FROM online_jobs WHERE id=?",jobId);
        if(j==null) throw missing();
        access.project(u,id(j,"project_id"));
        rechecks.expireProject(id(j,"project_id"));
        var nodes=db.rows("SELECT node_key,status,executed,blocked_by,summary FROM online_job_nodes WHERE job_id=? ORDER BY execution_order",jobId)
                .stream().map(n->map("nodeKey",n.get("node_key"),"status",n.get("status"),"executed",n.get("executed"),
                        "blockedBy",jsonList(n.get("blocked_by")),"summary",jsonMap(n.get("summary")))).toList();
        var results=new ArrayList<Map<String,Object>>();
        for(var c:db.rows("SELECT node_key,detail FROM online_case_results WHERE job_id=? ORDER BY node_key,case_no",jobId)) {
            var detail=jsonMap(c.get("detail")); detail.put("nodeKey",c.get("node_key")); results.add(detail);
        }
        var result=j.get("result")==null?new LinkedHashMap<String,Object>():jsonMap(j.get("result"));
        result.put("cases",results);
        return map("id",jobId,"nodeKey",j.get("node_key"),"kind",j.get("kind"),"status",j.get("status"),"snapshotId",j.get("snapshot_id"),
            "version",j.get("snapshot_id")==null?null:snapshotVersion(id(j,"snapshot_id")),"sourceJobId",j.get("source_job_id"),
            "targetKeys",jsonMap(j.get("payload")).get("targetKeys"),"nodeResults",nodes,
            "canRetry","system_error".equals(j.get("status"))&&Set.of("submit","recheck","retry").contains(String.valueOf(j.get("kind")))
                    &&db.one("SELECT id FROM online_jobs WHERE source_job_id=? LIMIT 1",jobId)==null,
            "result",result);
    }
    private Map<String,Object> jsonMap(Object value) { try{return db.gson.fromJson(String.valueOf(value),Map.class);}catch(Exception e){return Map.of();} }
}

