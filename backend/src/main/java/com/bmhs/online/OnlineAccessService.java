package com.bmhs.online;

import com.bmhs.auth.AuthModels.AuthenticatedUser;
import com.bmhs.auth.AuthContext;
import com.bmhs.experimentcreation.ApiException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import java.util.Map;
import static com.bmhs.online.OnlineStore.id;

@Service
public class OnlineAccessService {
    private final OnlineStore store;
    public OnlineAccessService(OnlineStore store) { this.store=store; }
    public static ApiException missing() { return new ApiException(HttpStatus.NOT_FOUND,"ONLINE_NOT_FOUND","资源不存在"); }
    public static ApiException forbidden() { return new ApiException(HttpStatus.FORBIDDEN,"ONLINE_FORBIDDEN","无权访问此资源"); }
    public static ApiException invalid(String message) { return new ApiException(HttpStatus.BAD_REQUEST,"ONLINE_INVALID",message); }
    public static ApiException conflict(String message) { return new ApiException(HttpStatus.CONFLICT,"ONLINE_CONFLICT",message); }
    public static ApiException conflict(String code,String message) { return new ApiException(HttpStatus.CONFLICT,code,message); }

    public void teacher(AuthenticatedUser user, long courseId) {
        AuthContext.requireRole(user,"teacher");
        if (store.one("SELECT id FROM courses WHERE id=? AND teacher_id=? AND status='active'",courseId,user.id())==null)
            throw forbidden();
    }
    public Map<String,Object> classroom(long classId) {
        var c=store.one("SELECT * FROM online_classes WHERE id=?",classId);
        if(c==null) throw missing();
        return c;
    }
    public Map<String,Object> publication(long publicationId) {
        var p=store.one("SELECT p.*,c.course_id FROM online_publications p JOIN online_classes c ON c.id=p.class_id WHERE p.id=?",publicationId);
        if(p==null) throw missing();
        return p;
    }
    public Map<String,Object> studentPublication(AuthenticatedUser user,long publicationId) {
        AuthContext.requireRole(user,"student");
        var p=publication(publicationId);
        if (!"published".equals(p.get("status")) && !"closed".equals(p.get("status"))
                && !"archived".equals(p.get("status"))) throw forbidden();
        if(store.one("""
            SELECT 1 FROM online_class_members m JOIN course_members cm ON cm.student_id=m.student_id
            WHERE m.class_id=? AND m.student_id=? AND cm.course_id=? AND cm.status='active'
            """,id(p,"class_id"),user.id(),id(p,"course_id"))==null) throw forbidden();
        return p;
    }
    public Map<String,Object> project(AuthenticatedUser user,long projectId) {
        AuthContext.requireRole(user,"student");
        var p=store.one("SELECT * FROM online_projects WHERE id=? AND student_id=?",projectId,user.id());
        if(p==null) throw missing();
        studentPublication(user,id(p,"publication_id"));
        return p;
    }
    public void writable(Map<String,Object> publication) {
        if (!"published".equals(publication.get("status")) ||
                store.one("SELECT id FROM online_publications WHERE id=? AND deadline>UTC_TIMESTAMP(6)",
                    id(publication,"id"))==null)
            throw conflictClosed();
    }
    private ApiException conflictClosed() {
        return new ApiException(HttpStatus.CONFLICT,"ONLINE_CLOSED","实验已截止或关闭");
    }
}

