package com.bmhs.online;

import com.bmhs.online.template.OnlineTemplateRegistry;
import org.junit.jupiter.api.Test;
import java.util.List;
import static org.junit.jupiter.api.Assertions.*;

class OnlineScopeTest {
    @Test void computesDependencyClosureWithoutUnrelatedBranches() {
        var template=new OnlineTemplateRegistry().load("score-analysis");
        var service=new OnlineProjectService(null,null,null,null,180);
        assertEquals(List.of("passed","rate"),service.scope(template,"rate"));
        assertEquals(List.of("percent","render"),service.scope(template,"render"));
        assertEquals(7,service.scope(template,"report").size());
        assertEquals(List.of("average"),service.scope(template,"average"));
    }
}

