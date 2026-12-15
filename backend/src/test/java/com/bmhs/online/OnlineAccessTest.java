package com.bmhs.online;

import com.bmhs.auth.AuthModels.AuthenticatedUser;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static com.bmhs.online.OnlineStore.map;

class OnlineAccessTest {
    @Test void anotherStudentCannotOpenProject() {
        var store=mock(OnlineStore.class);
        var access=new OnlineAccessService(store);
        var student=new AuthenticatedUser(2,"b@example.test","B","student");
        when(store.one("SELECT * FROM online_projects WHERE id=? AND student_id=?",10L,2L)).thenReturn(null);
        assertThrows(RuntimeException.class,()->access.project(student,10));
    }
    @Test void teacherCannotUseStudentEndpoint() {
        var access=new OnlineAccessService(mock(OnlineStore.class));
        var teacher=new AuthenticatedUser(1,"t@example.test","T","teacher");
        assertThrows(RuntimeException.class,()->access.project(teacher,10));
    }
}

