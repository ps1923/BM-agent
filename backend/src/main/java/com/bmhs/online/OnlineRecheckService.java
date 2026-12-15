package com.bmhs.online;

import com.bmhs.auth.AuthModels.AuthenticatedUser;
import com.bmhs.online.template.OnlineTemplateModels.Template;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import static com.bmhs.online.OnlineAccessService.*;
import static com.bmhs.online.OnlineStore.*;
import static com.bmhs.online.OnlineModels.*;

/** Owns manual recheck/retry batches and the per-project submission lock. */
@Service
public class OnlineRecheckService {
    private final OnlineStore db;
    private final OnlineAccessService access;
    private final OnlinePublicationService publications;
    private final int maxSeconds;

    public OnlineRecheckService(OnlineStore db, OnlineAccessService access,
            OnlinePublicationService publications, @Value("${online.judge.max-seconds:180}") int maxSeconds) {
        this.db=db; this.access=access; this.publications=publications;
        this.maxSeconds=Math.max(30,maxSeconds);
    }

    public void expireProject(long projectId) {
        db.update("""
            UPDATE online_jobs SET status='system_error',lease_token=NULL,lease_until=NULL,
            finished_at=UTC_TIMESTAMP(6),result=JSON_OBJECT('status','system_error','error','deadline_exceeded')
            WHERE project_id=? AND kind IN ('submit','recheck','retry') AND status IN ('queued','running')
              AND deadline_at IS NOT NULL AND deadline_at<=UTC_TIMESTAMP(6)""", projectId);
        db.update("""
            UPDATE online_job_nodes n JOIN online_jobs j ON j.id=n.job_id
            SET n.status='system_error',n.finished_at=UTC_TIMESTAMP(6),
              n.summary=JSON_OBJECT('status','system_error','error','deadline_exceeded')
            WHERE j.project_id=? AND j.status='system_error' AND n.status IN ('queued','running')""", projectId);
        db.update("""
            UPDATE online_node_progress p JOIN online_jobs j ON j.snapshot_id=p.latest_snapshot_id
            SET p.status='system_error' WHERE j.project_id=? AND j.kind='submit'
              AND j.status='system_error' AND p.node_key=j.node_key AND p.status IN ('queued','running')""",projectId);
        db.update("""
            UPDATE online_node_progress p JOIN online_jobs j ON j.snapshot_id=p.latest_snapshot_id
            SET p.status='recheck_required',p.validated_snapshot_id=NULL,p.dependency_hash=NULL
            WHERE j.project_id=? AND j.kind IN ('recheck','retry') AND j.status='system_error'
              AND p.status='queued'""", projectId);
    }

    public Long activeJob(long projectId) {
        expireProject(projectId);
        var row=db.one("SELECT id FROM online_jobs WHERE project_id=? AND kind IN ('submit','recheck','retry') AND status IN ('queued','running') ORDER BY id DESC LIMIT 1",projectId);
        return row==null?null:id(row,"id");
    }
    public void expireProjectForJob(long jobId) {
        var row=db.one("SELECT project_id FROM online_jobs WHERE id=?",jobId);
        if(row!=null) expireProject(id(row,"project_id"));
    }

    @Transactional
    public Map<String,Object> start(AuthenticatedUser user,long projectId,RecheckRequest request) {
        validateRequestId(request.clientRequestId());
        access.project(user,projectId);
        var p=db.one("SELECT * FROM online_projects WHERE id=? FOR UPDATE",projectId);
        expireProject(projectId);
        String requestHash=hash("recheck\n"+request.baseVersion());
        var previous=db.one("SELECT id,snapshot_id,status,payload FROM online_jobs WHERE project_id=? AND request_id=?",
                projectId,request.clientRequestId());
        if(previous!=null) {
            if(!requestHash.equals(db.one("SELECT request_hash FROM online_jobs WHERE id=?",id(previous,"id")).get("request_hash")))
                throw conflict("ONLINE_REQUEST_REUSED","请求编号已用于其他操作");
            return receipt(id(previous,"id"),id(previous,"snapshot_id"),request.baseVersion(),"recheck",
                    parseTargets(previous.get("payload")),previous.get("status"));
        }
        checkVersion(p,request.baseVersion());
        var pub=access.publication(id(p,"publication_id")); access.writable(pub);
        if(activeJob(projectId)!=null) throw conflict("ONLINE_RECHECK_ACTIVE","当前项目有验收任务正在执行");
        if(db.one("SELECT id FROM online_jobs WHERE project_id=? AND kind='submit' AND status IN ('queued','running') LIMIT 1",projectId)!=null)
            throw conflict("ONLINE_RECHECK_ACTIVE","请等待当前节点验收结束");
        long snapshot=currentSnapshot(projectId,request.baseVersion());
        Template template=publications.loadTemplate(id(pub,"template_version_id"));
        var targets=db.rows("SELECT node_key FROM online_node_progress WHERE project_id=? AND status='recheck_required' AND last_passed_snapshot_id IS NOT NULL",projectId).stream().map(x->String.valueOf(x.get("node_key"))).toList();
        if(targets.isEmpty()) throw conflict("ONLINE_NOTHING_TO_RECHECK","当前没有可复验节点");
        List<String> ordered=new ArrayList<>(); for(var n:template.manifest().nodes()) if(targets.contains(n.key())) ordered.add(n.key());
        if(ordered.isEmpty()) throw conflict("ONLINE_NOTHING_TO_RECHECK","当前没有可复验节点");
        long job=insertBatch(projectId,snapshot,ordered.get(0),"recheck",request,requestHash,null,ordered);
        return receipt(job,snapshot,request.baseVersion(),"recheck",ordered,"queued");
    }

    @Transactional
    public Map<String,Object> retry(AuthenticatedUser user,long sourceJobId,RecheckRequest request) {
        validateRequestId(request.clientRequestId());
        var source=db.one("SELECT * FROM online_jobs WHERE id=?",sourceJobId);
        if(source==null) throw missing();
        long projectId=id(source,"project_id"); access.project(user,projectId);
        var p=db.one("SELECT * FROM online_projects WHERE id=? FOR UPDATE",projectId);
        expireProject(projectId);
        String requestHash=hash("retry\n"+sourceJobId+"\n"+request.baseVersion());
        var previous=db.one("SELECT id,snapshot_id,status,payload,request_hash FROM online_jobs WHERE project_id=? AND request_id=?",
                projectId,request.clientRequestId());
        if(previous!=null) {
            if(!requestHash.equals(previous.get("request_hash"))) throw conflict("ONLINE_REQUEST_REUSED","请求编号已用于其他操作");
            return receipt(id(previous,"id"),id(previous,"snapshot_id"),request.baseVersion(),"retry",
                    parseTargets(previous.get("payload")),previous.get("status"));
        }
        checkVersion(p,request.baseVersion());
        Object sourceSnapshot=source.get("snapshot_id");
        Long currentSnapshot=currentSnapshotNullable(projectId,request.baseVersion());
        if(!"system_error".equals(source.get("status")) || sourceSnapshot==null || currentSnapshot==null
                || ((Number)sourceSnapshot).longValue()!=currentSnapshot
                || db.one("SELECT id FROM online_jobs WHERE source_job_id=? LIMIT 1",sourceJobId)!=null
                || !Set.of("submit","recheck","retry").contains(String.valueOf(source.get("kind"))))
            throw conflict("ONLINE_RETRY_INVALID","仅可重试当前版本的平台故障任务");
        access.writable(access.publication(id(p,"publication_id")));
        if(activeJob(projectId)!=null) throw conflict("ONLINE_RECHECK_ACTIVE","当前项目有验收任务正在执行");
        var sourceNodes=db.rows("SELECT * FROM online_job_nodes WHERE job_id=? ORDER BY execution_order",sourceJobId);
        var targets=sourceNodes.stream().filter(n->Boolean.TRUE.equals(n.get("is_target"))
                && Set.of("queued","running","system_error").contains(String.valueOf(n.get("status"))))
                .map(n->String.valueOf(n.get("node_key"))).toList();
        if(targets.isEmpty()) throw conflict("ONLINE_RETRY_INVALID","此任务没有可继续的节点");
        long snapshot=id(source,"snapshot_id");
        long job=db.insert("""
            INSERT INTO online_jobs(project_id,snapshot_id,node_key,kind,request_id,request_hash,source_job_id,deadline_at,payload)
            VALUES (?,?,?,'retry',?,?,?,DATE_ADD(UTC_TIMESTAMP(6),INTERVAL ? SECOND),?)""",projectId,snapshot,
                targets.get(0),request.clientRequestId(),requestHash,sourceJobId,maxSeconds,
                db.json(map("targetKeys",targets,"version",request.baseVersion(),"sourceJobId",sourceJobId)));
        int order=0;
        for(var old:sourceNodes) {
            String nk=String.valueOf(old.get("node_key")); boolean target=targets.contains(nk);
            if(target) db.update("INSERT INTO online_job_nodes(job_id,node_key,execution_order,is_target,status) VALUES (?,?,?,TRUE,'queued')",
                    job,nk,order++);
            else db.update("""
                INSERT INTO online_job_nodes(job_id,node_key,execution_order,is_target,status,executed,blocked_by,summary,started_at,finished_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",job,nk,order++,old.get("is_target"),old.get("status"),old.get("executed"),
                    old.get("blocked_by"),old.get("summary"),old.get("started_at"),old.get("finished_at"));
            if(!target) db.update("""
                INSERT INTO online_case_results(job_id,node_key,case_no,passed,detail)
                SELECT ?,node_key,case_no,passed,detail FROM online_case_results WHERE job_id=? AND node_key=?""",
                job,sourceJobId,nk);
        }
        return receipt(job,snapshot,request.baseVersion(),"retry",targets,"queued");
    }

    private long insertBatch(long projectId,long snapshot,String node,String kind,RecheckRequest req,String requestHash,
            Long source,List<String> targets) {
        long job=db.insert("""
            INSERT INTO online_jobs(project_id,snapshot_id,node_key,kind,request_id,request_hash,source_job_id,deadline_at,payload)
            VALUES (?,?,?,?,?,?,?,DATE_ADD(UTC_TIMESTAMP(6),INTERVAL ? SECOND),?)""",projectId,snapshot,node,kind,
                req.clientRequestId(),requestHash,source,maxSeconds,db.json(map("targetKeys",targets,"version",req.baseVersion())));
        int order=0;
        for(String target:targets)
            db.update("INSERT INTO online_job_nodes(job_id,node_key,execution_order,is_target,status) VALUES (?,?,?,TRUE,'queued')",
                    job,target,order++);
        return job;
    }
    private void checkVersion(Map<String,Object> p,int version) {
        if(id(p,"version_no")!=version) throw conflict("ONLINE_VERSION_CHANGED","项目版本已变化，请刷新后重试");
    }
    private void validateRequestId(String value) {
        try { UUID.fromString(value); } catch(Exception e) { throw invalid("请求编号须为 UUID"); }
    }
    private long currentSnapshot(long project,int version) {
        Long value=currentSnapshotNullable(project,version);
        if(value==null) throw conflict("ONLINE_NOTHING_TO_RECHECK","当前版本没有正式快照");
        return value;
    }
    private Long currentSnapshotNullable(long project,int version) {
        var row=db.one("SELECT id FROM online_snapshots WHERE project_id=? AND version_no=?",project,version);
        return row==null?null:id(row,"id");
    }
    private List<String> parseTargets(Object payload) {
        try { return (List<String>)db.gson.fromJson(String.valueOf(payload),Map.class).get("targetKeys"); }
        catch(Exception e) { return List.of(); }
    }
    private Map<String,Object> receipt(long job,long snapshot,int version,String kind,List<String> targets,Object status) {
        return map("jobId",job,"snapshotId",snapshot,"version",version,"kind",kind,"targetKeys",targets,"status",status);
    }
}
