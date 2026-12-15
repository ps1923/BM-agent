package com.bmhs.online.template;

import org.springframework.stereotype.Component;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import static com.bmhs.online.template.OnlineTemplateModels.*;

@Component
public class OnlineTemplateValidator {
    public void validate(Template template) {
        Manifest m = template.manifest();
        if (!"python".equals(m.language()) || !"python312".equals(m.environment()) || m.nodes().isEmpty())
            throw new IllegalArgumentException("模板环境或节点无效");
        Set<String> keys = new HashSet<>(), files = new HashSet<>();
        int roots = 0;
        for (Node n : m.nodes()) {
            if (n.key() == null || !n.key().matches("[a-z][a-z0-9-]{0,29}") || !keys.add(n.key())
                    || n.file() == null || !n.file().matches("[a-z][a-z0-9_]*\\.py") || !files.add(n.file())
                    || !template.files().containsKey(n.file()) || n.entry() == null
                    || !n.entry().matches("[a-z_][a-z0-9_]*\\([a-z, ]+\\)")
                    || !"score-analysis-v1".equals(n.ruleId()) || n.publicInputs() == null
                    || n.publicInputs().isEmpty() || n.publicInputs().size() > 30)
                throw new IllegalArgumentException("节点、文件、入口或用例无效");
            if (n.parentKey() == null) roots++;
            String function = n.entry().substring(0, n.entry().indexOf('('));
            if (!java.util.regex.Pattern.compile("(?m)^\\s*def\\s+" +
                    java.util.regex.Pattern.quote(function) + "\\s*\\(")
                    .matcher(template.files().get(n.file())).find())
                throw new IllegalArgumentException("起始文件缺少入口：" + n.file());
        }
        if (roots != 1) throw new IllegalArgumentException("必须有一个根节点");
        for (Node n : m.nodes()) {
            if (n.parentKey() != null && !keys.contains(n.parentKey())) throw new IllegalArgumentException("父节点不存在");
            if (n.prerequisiteKeys() == null || !keys.containsAll(n.prerequisiteKeys())
                    || n.prerequisiteKeys().contains(n.key())
                    || new HashSet<>(n.prerequisiteKeys()).size() != n.prerequisiteKeys().size())
                throw new IllegalArgumentException("前置节点无效");
            visit(n.key(), m, new HashSet<>(), new HashSet<>());
            if (n.parentKey() != null && m.nodes().stream().noneMatch(p ->
                    p.key().equals(n.parentKey()) && p.prerequisiteKeys().contains(n.key())))
                throw new IllegalArgumentException("父节点缺少子节点依赖");
        }
    }

    private void visit(String key, Manifest m, Set<String> active, Set<String> done) {
        if (done.contains(key)) return;
        if (!active.add(key)) throw new IllegalArgumentException("依赖存在环");
        Node n = m.nodes().stream().filter(x -> x.key().equals(key)).findFirst().orElseThrow();
        for (String d : n.prerequisiteKeys()) visit(d, m, active, done);
        active.remove(key);
        done.add(key);
    }
}

