package com.bmhs.online;

import com.bmhs.auth.AuthModels.AuthenticatedUser;
import com.bmhs.experimentcreation.ApiException;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static com.bmhs.online.OnlineModels.RecheckRequest;

class OnlineRecheckServiceTest {
    @Test void rejectsMalformedRequestIdsBeforeReadingProject() {
        var store=mock(OnlineStore.class);
        var access=mock(OnlineAccessService.class);
        var service=new OnlineRecheckService(store,access,mock(OnlinePublicationService.class),180);
        var student=new AuthenticatedUser(7,"student@example.test","Student","student");
        var error=assertThrows(ApiException.class,()->service.start(student,12,new RecheckRequest(9,"not-a-uuid")));
        assertEquals("ONLINE_INVALID",error.code());
        verifyNoInteractions(store,access);
    }

    @Test void rejectsMalformedRetryRequestIdsBeforeReadingJob() {
        var store=mock(OnlineStore.class);
        var service=new OnlineRecheckService(store,mock(OnlineAccessService.class),mock(OnlinePublicationService.class),180);
        var student=new AuthenticatedUser(7,"student@example.test","Student","student");
        var error=assertThrows(ApiException.class,()->service.retry(student,55,new RecheckRequest(9,"bad")));
        assertEquals("ONLINE_INVALID",error.code());
        verifyNoInteractions(store);
    }
}
