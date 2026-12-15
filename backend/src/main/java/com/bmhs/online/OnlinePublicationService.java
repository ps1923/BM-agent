package com.bmhs.online;

import com.bmhs.auth.AuthContext;
import com.bmhs.auth.AuthModels.AuthenticatedUser;
import com.bmhs.online.template.*;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import static com.bmhs.online.OnlineAccessService.*;
import static com.bmhs.online.OnlineStore.*;
import static com.bmhs.online.OnlineModels.*;
import static com.bmhs.online.template.OnlineTemplateModels.*;

@Service
public class OnlinePublicationService {
    private final OnlineStore db;
    private final OnlineAccessService access;
    private final OnlineTemplateRegistry registry;
    private final OnlineTemplateValidator validator;
    public OnlinePublicationService(OnlineStore db, OnlineAccessService access, OnlineTemplateRegistry registry,
                                    OnlineTemplateValidator validator) {
        this.db=db; this.access=access; this.registry=registry; this.validator=validator;
    }
    public List<Map<String,Object>> classes(AuthenticatedUser u) {
        AuthContext.requireRole(u,"teacher");
        return db.rows("""
            SELECT c.id,c.course_id,c.name FROM online_classes c JOIN courses s ON s.id=c.course_id
            WHERE s.teacher_id=? AND s.status='active' ORDER BY c.id DESC
            """,u.id());
    }
    public List<Map<String,Object>> members(AuthenticatedUser u,long classId) {
        var c=access.classroom(classId); access.teacher(u,id(c,"course_id"));
        return db.rows("""
            SELECT u.id,u.display_name,u.email,CASE WHEN m.student_id IS NULL THEN 0 ELSE 1 END AS selected
            FROM course_members cm JOIN users u ON u.id=cm.student_id
            LEFT JOIN online_class_members m ON m.class_id=? AND m.student_id=u.id
            WHERE cm.course_id=? AND cm.status='active' AND u.role='student' ORDER BY u.id
            """,classId,id(c,"course_id"));
    }
    @Transactional
    public long createClass(AuthenticatedUser u,ClassRequest r) {
        access.teacher(u,r.courseId());
        if(r.name()==null || r.name().isBlank() || r.name().length()>150) throw invalid("班级名称无效");
        return db.insert("INSERT INTO online_classes(course_id,name) VALUES (?,?)",r.courseId(),r.name().trim());
    }
    @Transactional
    public void setMembers(AuthenticatedUser u,long classId,List<Long> ids) {
        var c=access.classroom(classId); long course=id(c,"course_id"); access.teacher(u,course);
        if(ids==null || ids.size()>1000 || ids.stream().anyMatch(Objects::isNull)
                || new HashSet<>(ids).size()!=ids.size()) throw invalid("学生列表无效");
        for(long student:ids) if(db.one("""
            SELECT u.id FROM course_members m JOIN users u ON u.id=m.student_id
            WHERE m.course_id=? AND m.student_id=? AND m.status='active' AND u.role='student'
            """,course,student)==null) throw invalid("学生不属于该课程");
        db.update("DELETE FROM online_class_members WHERE class_id=?",classId);
        for(long student:ids) db.update("INSERT INTO online_class_members(class_id,student_id) VALUES (?,?)",classId,student);
    }
    public Template template(AuthenticatedUser u,String key) {
        AuthContext.requireRole(u,"teacher");
        try { return registry.load(key); } catch(IllegalArgumentException e) { throw invalid(e.getMessage()); }
    }
    private void validateTemplate(Template t) {
        try { validator.validate(t); } catch(RuntimeException e) { throw invalid("模板无效："+e.getMessage()); }
        Template base;
        try { base=registry.load(t.manifest().id()); } catch(IllegalArgumentException e) { throw invalid("未知模板"); }
        Manifest m=t.manifest(), b=base.manifest();
        if(m.version()!=b.version() || !com.google.gson.JsonParser.parseString(db.json(m.parameters()))
                .equals(com.google.gson.JsonParser.parseString(db.json(b.parameters()))) || m.nodes().size()!=b.nodes().size()
                || !t.files().keySet().equals(base.files().keySet())) throw invalid("模板结构不能修改");
        for(Node n:m.nodes()) {
            Node ref=b.nodes().stream().filter(x->x.key().equals(n.key())).findFirst().orElseThrow(()->invalid("未知节点"));
            if(!Objects.equals(n.parentKey(),ref.parentKey()) || !n.prerequisiteKeys().equals(ref.prerequisiteKeys())
                    || !n.file().equals(ref.file()) || !n.entry().equals(ref.entry()) || !n.ruleId().equals(ref.ruleId())
                    || n.title()==null || n.title().isBlank() || n.title().length()>150
                    || n.task()==null || n.task().isBlank() || n.task().length()>2000
                    || n.concept()==null || n.concept().isBlank() || n.concept().length()>160)
                throw invalid("节点结构或说明无效");
            for(List<Object> args:n.publicInputs()) validateInput(n.key(),args);
        }
        for(String s:t.files().values()) if(s==null || s.length()>100000) throw invalid("初始文件过大");
        // A valid default is required for parameterized tests. AST validation is also performed by the worker.
        if(!java.util.regex.Pattern.compile("(?m)^PASS_SCORE\\s*=\\s*(?:100|[0-9]{1,2})\\s*(?:#.*)?$")
                .matcher(t.files().get("passed.py")).find()) throw invalid("初始 PASS_SCORE 无效");
    }
    void validateInput(String key,List<Object> args) {
        if(args==null) throw invalid("用例参数为空");
        boolean ok=switch(key) {
            case "passed" -> args.size()==1 && score(args.get(0));
            case "average","rate","stats","report" -> args.size()==1 && scores(args.get(0));
            case "percent" -> args.size()==1 && ratio(args.get(0));
            case "render" -> args.size()==2 && score(args.get(0)) && ratio(args.get(1));
            default -> false;
        };
        if(!ok) throw invalid("用例参数类型不匹配："+key);
    }
    private boolean score(Object x) { return x instanceof Number n && n.doubleValue()>=0 && n.doubleValue()<=100 && n.doubleValue()==Math.rint(n.doubleValue()); }
    private boolean ratio(Object x) { return x instanceof Number n && n.doubleValue()>=0 && n.doubleValue()<=1; }
    private boolean scores(Object x) { return x instanceof List<?> l && l.size()<=1000 && l.stream().allMatch(this::score); }

    private LocalDateTime deadline(String value) {
        try { return LocalDateTime.ofInstant(OffsetDateTime.parse(value).toInstant(),ZoneOffset.UTC); }
        catch(Exception e) { throw invalid("截止时间须包含时区"); }
    }
    @Transactional
    public long create(AuthenticatedUser u,PublicationRequest r) {
        var c=access.classroom(r.classId()); access.teacher(u,id(c,"course_id"));
        validateTemplate(r.template());
        Map<String,String> mapping=checkExperiment(u,r.experimentId(),r.template(),r.nodeMapping());
        LocalDateTime end=deadline(r.deadline());
        long templateId=saveTemplate(r.template());
        return db.insert("""
            INSERT INTO online_publications(class_id,template_version_id,experiment_id,experiment_node_map,title,requirements,deadline)
            VALUES (?,?,?,?,?,?,?)
            """,r.classId(),templateId,r.experimentId(),db.json(mapping),r.title(),r.requirements(),end.toString().replace('T',' '));
    }
    private long saveTemplate(Template template) {
        String manifest=db.json(template.manifest()), files=db.json(template.files());
        String hash=hash(manifest+"\n"+files);
        db.update("""
            INSERT INTO online_template_versions(template_key,version_no,manifest,files,content_hash)
            VALUES (?,?,?,?,?) ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
            """,template.manifest().id(),template.manifest().version(),manifest,files,hash);
        return id(db.one("SELECT id FROM online_template_versions WHERE template_key=? AND content_hash=?",
                template.manifest().id(),hash),"id");
    }
    @Transactional
    public void updateDraft(AuthenticatedUser u,long pubId,PublicationRequest r) {
        var p=access.publication(pubId); access.teacher(u,id(p,"course_id"));
        p=db.one("SELECT * FROM online_publications WHERE id=? FOR UPDATE",pubId);
        if(!"draft".equals(p.get("status"))) throw conflict("仅草稿可以修改");
        if(id(p,"class_id")!=r.classId()) throw invalid("草稿所属班级不能变更");
        validateTemplate(r.template()); var mapping=checkExperiment(u,r.experimentId(),r.template(),r.nodeMapping());
        long templateId=saveTemplate(r.template());
        db.update("""
            UPDATE online_publications SET template_version_id=?,experiment_id=?,experiment_node_map=?,title=?,requirements=?,deadline=? WHERE id=?
            """,templateId,r.experimentId(),db.json(mapping),r.title(),r.requirements(),deadline(r.deadline()).toString().replace('T',' '),pubId);
    }
    public Map<String,Object> draft(AuthenticatedUser u,long pubId) {
        var p=access.publication(pubId); access.teacher(u,id(p,"course_id"));
        return map("classId",p.get("class_id"),"title",p.get("title"),"requirements",p.get("requirements"),
            "deadline",p.get("deadline"),"experimentId",p.get("experiment_id"),"nodeMapping",mapping(p.get("experiment_node_map")),
            "template",loadTemplate(id(p,"template_version_id")));
    }
    private Map<String,String> mapping(Object raw) {
        if(raw==null) return Map.of();
        Map<String,String> result=db.gson.fromJson(String.valueOf(raw),
                new com.google.gson.reflect.TypeToken<Map<String,String>>(){}.getType());
        return result==null?Map.of():result;
    }
    private Map<String,String> checkExperiment(AuthenticatedUser u,Long experimentId,Template t,Map<String,String> supplied) {
        if(experimentId==null) return Map.of();
        if(db.one("SELECT id FROM experiments WHERE id=? AND creator_id=?",experimentId,u.id())==null) throw forbidden();
        var rows=db.rows("""
            SELECT n.sequence_code,p.sequence_code AS parent_key FROM experiment_nodes n
            LEFT JOIN experiment_nodes p ON p.id=n.parent_node_id WHERE n.experiment_id=?
            """,experimentId);
        if(rows.size()!=t.manifest().nodes().size()) throw invalid("实验树与模板不匹配");
        Map<String,String> keys=supplied==null || supplied.isEmpty()?new HashMap<>():new HashMap<>(supplied);
        if(keys.isEmpty()) for(Node n:t.manifest().nodes()) keys.put(n.key(),n.key());
        var templateKeys=new HashSet<String>();
        t.manifest().nodes().forEach(n->templateKeys.add(n.key()));
        var experimentKeys=new HashSet<String>();
        rows.forEach(x->experimentKeys.add((String)x.get("sequence_code")));
        if(!keys.keySet().equals(experimentKeys) || !new HashSet<>(keys.values()).equals(templateKeys))
            throw invalid("节点映射须一一对应实验与模板节点");
        Map<String,String> reverse=new HashMap<>();
        keys.forEach((a,b)->reverse.put(b,a));
        for(Node n:t.manifest().nodes()) {
            String experimentKey=reverse.get(n.key());
            String parent=n.parentKey()==null?null:reverse.get(n.parentKey());
            if(rows.stream().noneMatch(x->experimentKey.equals(x.get("sequence_code")) &&
                    Objects.equals(parent,x.get("parent_key")))) throw invalid("实验节点与模板不匹配");
            var deps=db.rows("""
                SELECT a.sequence_code FROM node_dependencies d JOIN experiment_nodes a ON a.id=d.from_node_id
                JOIN experiment_nodes b ON b.id=d.to_node_id WHERE b.experiment_id=? AND b.sequence_code=?
                """,experimentId,experimentKey);
            Set<String> dependencyKeys=new HashSet<>();
            deps.forEach(x->dependencyKeys.add((String)x.get("sequence_code")));
            var expected=new HashSet<String>();
            n.prerequisiteKeys().forEach(k->expected.add(reverse.get(k)));
            if(!dependencyKeys.equals(expected)) throw invalid("实验依赖与模板不匹配");
        }
        return keys;
    }
    @Transactional
    public void publish(AuthenticatedUser u,long pubId) {
        var p=access.publication(pubId); access.teacher(u,id(p,"course_id"));
        p=db.one("SELECT * FROM online_publications WHERE id=? FOR UPDATE",pubId);
        if(!"draft".equals(p.get("status"))) throw conflict("仅草稿可以发布");
        Template t=loadTemplate(id(p,"template_version_id")); validateTemplate(t);
        for(Node n:t.manifest().nodes()) {
            db.update("INSERT INTO online_node_bindings(publication_id,node_key,file_path,config) VALUES (?,?,?,?)",
                    pubId,n.key(),n.file(),db.json(n));
            for(List<Object> input:n.publicInputs()) db.update("""
                INSERT INTO online_test_cases(publication_id,node_key,visibility,input_json,rule_id)
                VALUES (?,?,'public',?,?)
                """,pubId,n.key(),db.json(input),n.ruleId());
            for(List<?> input:hidden(n.key())) db.update("""
                INSERT INTO online_test_cases(publication_id,node_key,visibility,input_json,rule_id)
                VALUES (?,?,'hidden',?,?)
                """,pubId,n.key(),db.json(input),n.ruleId());
        }
        db.update("UPDATE online_publications SET status='published' WHERE id=?",pubId);
    }
    private List<List<?>> hidden(String k) {
        return switch(k) {
            case "passed" -> List.of(List.of(0),List.of(59),List.of(60),List.of(79),List.of(80),List.of(100));
            case "average","rate","stats","report" -> List.of(List.of(List.of()),List.of(List.of(0,59,60,79,80,100)));
            case "percent" -> List.of(List.of(0.3333),List.of(1));
            case "render" -> List.of(List.of(0,0),List.of(79.5,0.5));
            default -> throw invalid("未知规则");
        };
    }
    public Template loadTemplate(long id) {
        var row=db.one("SELECT manifest,files FROM online_template_versions WHERE id=?",id);
        if(row==null) throw missing();
        var m=db.parse(row.get("manifest"),Manifest.class);
        Map<String,String> files=db.gson.fromJson(String.valueOf(row.get("files")),
            new com.google.gson.reflect.TypeToken<Map<String,String>>(){}.getType());
        return new Template(m,files);
    }
    public List<Map<String,Object>> list(AuthenticatedUser u) {
        if("teacher".equals(u.role())) return db.rows("""
            SELECT p.id,p.title,p.status,p.deadline,c.name AS class_name,c.course_id FROM online_publications p
            JOIN online_classes c ON c.id=p.class_id JOIN courses s ON s.id=c.course_id
            WHERE s.teacher_id=? ORDER BY p.id DESC
            """,u.id());
        AuthContext.requireRole(u,"student");
        return db.rows("""
            SELECT p.id,p.title,p.status,p.deadline,c.name AS class_name FROM online_publications p
            JOIN online_classes c ON c.id=p.class_id JOIN online_class_members m ON m.class_id=c.id
            JOIN course_members cm ON cm.course_id=c.course_id AND cm.student_id=m.student_id
            WHERE m.student_id=? AND cm.status='active' AND p.status IN ('published','closed','archived') ORDER BY p.id DESC
            """,u.id());
    }
    public List<Map<String,Object>> linked(AuthenticatedUser u,long experimentId) {
        AuthContext.requireRole(u,"student");
        var rows=db.rows("""
            SELECT p.id,p.title,p.experiment_node_map,c.name AS class_name FROM online_publications p
            JOIN online_classes c ON c.id=p.class_id
            JOIN online_class_members m ON m.class_id=c.id
            JOIN course_members cm ON cm.course_id=c.course_id AND cm.student_id=m.student_id
            WHERE p.experiment_id=? AND m.student_id=? AND cm.status='active'
            AND p.status IN ('published','closed','archived') ORDER BY p.id
            """,experimentId,u.id());
        for(var row:rows) row.put("nodeMapping",mapping(row.remove("experiment_node_map")));
        return rows;
    }
    @Transactional
    public void close(AuthenticatedUser u,long pubId,boolean archive) {
        var p=access.publication(pubId); access.teacher(u,id(p,"course_id"));
        if(db.update("UPDATE online_publications SET status=? WHERE id=? AND status IN ('published','closed')",
                archive?"archived":"closed",pubId)==0) throw conflict("状态不能变更");
    }
}

