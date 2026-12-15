package com.bmhs.online;

import com.bmhs.auth.AuthModels.AuthenticatedUser;
import com.bmhs.online.template.OnlineTemplateModels.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import static com.bmhs.online.OnlineStore.*;
import static com.bmhs.online.OnlineAccessService.*;
import static com.bmhs.online.OnlineModels.*;

@Service
public class OnlineProjectService {
    private final OnlineStore db;
    private final OnlineAccessService access;
    private final OnlinePublicationService publications;
    public OnlineProjectService(OnlineStore db,OnlineAccessService access,OnlinePublicationService publications) {
        this.db=db; this.access=access; this.publications=publications;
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
        var p=access.project(u,projectId); var t=template(p);
        var nodes=new ArrayList<Map<String,Object>>();
        for(Node n:t.manifest().nodes()) {
            var progress=db.one("SELECT * FROM online_node_progress WHERE project_id=? AND node_key=?",projectId,n.key());
            var cases=db.rows("""
                SELECT input_json FROM online_test_cases WHERE publication_id=? AND node_key=? AND visibility='public' ORDER BY id
                """,id(p,"publication_id"),n.key()).stream().map(r->db.gson.fromJson(
                    String.valueOf(r.get("input_json")),Object.class)).toList();
            nodes.add(map("key",n.key(),"parentKey",n.parentKey(),"prerequisiteKeys",n.prerequisiteKeys(),
                "entry",n.entry(),"file",n.file(),"title",n.title(),"task",n.task(),"concept",n.concept(),
                "publicInputs",cases,"status",progress.get("status"),"scope",scope(t,n.key())));
        }
        var pub=access.publication(id(p,"publication_id"));
        boolean completed=nodes.stream().anyMatch(n->n.get("parentKey")==null && "passed".equals(n.get("status")));
        return map("projectId",projectId,"publicationId",p.get("publication_id"),"version",p.get("version_no"),
            "title",pub.get("title"),"requirements",pub.get("requirements"),"status",pub.get("status"),
            "completed",completed,"deadline",pub.get("deadline"),"files",files(projectId),"nodes",nodes);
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
                    "title",n.title(),"file",n.file(),"status",progress==null?"not_started":progress.get("status")));
        }
        return map("publicationId",publicationId,"projectId",projectId,"title",p.get("title"),"nodes",nodes);
    }
    private void fileAllowed(Node n,String path,String content) {
        if(!n.file().equals(path)) throw forbidden();
        if(content==null || content.length()>100000 || content.indexOf('\0')>=0) throw invalid("文件内容无效");
    }
    @Transactional
    public Map<String,Object> submit(AuthenticatedUser u,long projectId,String key,SaveRequest r) {
        access.project(u,projectId);
        var p=db.one("SELECT * FROM online_projects WHERE id=? FOR UPDATE",projectId);
        var pub=access.publication(id(p,"publication_id")); var t=template(p); Node n=node(t,key);
        fileAllowed(n,r.filePath(),r.content());
        try { UUID.fromString(r.clientRequestId()); } catch(Exception e) { throw invalid("请求编号须为 UUID"); }
        String requestHash=hash(key+"\n"+r.baseVersion()+"\n"+r.filePath()+"\n"+r.content());
        var existing=db.one("SELECT id,version_no,request_hash FROM online_snapshots WHERE project_id=? AND request_id=?",
                projectId,r.clientRequestId());
        if(existing!=null) {
            if(!requestHash.equals(existing.get("request_hash"))) throw conflict("请求编号已用于不同内容");
            var job=db.one("SELECT id,status FROM online_jobs WHERE snapshot_id=? AND kind='submit'",id(existing,"id"));
            return receipt(projectId,id(existing,"id"),id(existing,"version_no"),key,id(job,"id"),job.get("status"));
        }
        access.writable(pub);
        if(id(p,"version_no")!=r.baseVersion()) throw conflict("项目版本已变化，请合并后重试");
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
                    WHERE project_id=? AND node_key=? AND latest_snapshot_id IS NOT NULL
                    """,projectId,other.key());
        }
        db.update("""
            UPDATE online_node_progress SET status='queued',latest_snapshot_id=?,validated_snapshot_id=NULL,dependency_hash=NULL
            WHERE project_id=? AND node_key=?
            """,snapshot,projectId,key);
        long job=db.insert("""
            INSERT INTO online_jobs(project_id,snapshot_id,node_key,kind,payload) VALUES (?,?,?,'submit',?)
            """,projectId,snapshot,key,"{}");
        return receipt(projectId,snapshot,version,key,job,"queued");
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
        return db.rows("""
            SELECT s.id,s.version_no AS version,s.node_key,s.parameters,s.created_at,j.id AS job_id,j.status
            FROM online_snapshots s LEFT JOIN online_jobs j ON j.snapshot_id=s.id AND j.kind='submit'
            WHERE s.project_id=? ORDER BY s.version_no DESC
            """,projectId);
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
                "job",j==null?null:job(u,id(j,"id")));
    }
    public Map<String,Object> job(AuthenticatedUser u,long jobId) {
        var j=db.one("SELECT id,project_id,node_key,kind,status,result,snapshot_id FROM online_jobs WHERE id=?",jobId);
        if(j==null) throw missing();
        access.project(u,id(j,"project_id"));
        return map("id",jobId,"nodeKey",j.get("node_key"),"status",j.get("status"),"snapshotId",j.get("snapshot_id"),
            "result",j.get("result")==null?null:db.gson.fromJson(String.valueOf(j.get("result")),Object.class));
    }
}

