package com.bmhs.online;

import com.bmhs.online.template.*;
import org.junit.jupiter.api.Test;
import java.util.ArrayList;
import java.util.HashMap;
import static com.bmhs.online.template.OnlineTemplateModels.*;
import static org.junit.jupiter.api.Assertions.*;

class OnlineTemplateValidatorTest {
    final OnlineTemplateRegistry registry = new OnlineTemplateRegistry();
    final OnlineTemplateValidator validator = new OnlineTemplateValidator();

    @Test void presetIsCompleteAndValid() {
        var t=registry.load("score-analysis");
        assertEquals(7,t.manifest().nodes().size());
        assertEquals(8,t.files().size());
        assertDoesNotThrow(()->validator.validate(t));
    }
    @Test void rejectsDuplicateOrEscapingFile() {
        var t=registry.load("score-analysis");
        var nodes=new ArrayList<>(t.manifest().nodes());
        Node n=nodes.get(0);
        nodes.set(0,new Node(n.key(),n.parentKey(),n.prerequisiteKeys(),n.entry(),n.title(),n.task(),
                n.concept(),"../outside.py",n.ruleId(),n.publicInputs()));
        var m=t.manifest();
        assertThrows(IllegalArgumentException.class,()->validator.validate(new Template(
                new Manifest(m.id(),m.version(),m.language(),m.environment(),m.parameters(),nodes),t.files())));
    }
    @Test void rejectsCycle() {
        var t=registry.load("score-analysis");
        var nodes=new ArrayList<>(t.manifest().nodes());
        Node n=nodes.get(0);
        nodes.set(0,new Node(n.key(),n.parentKey(),java.util.List.of("report"),n.entry(),n.title(),
                n.task(),n.concept(),n.file(),n.ruleId(),n.publicInputs()));
        var m=t.manifest();
        assertThrows(IllegalArgumentException.class,()->validator.validate(new Template(
                new Manifest(m.id(),m.version(),m.language(),m.environment(),m.parameters(),nodes),t.files())));
    }
}

