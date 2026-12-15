package com.bmhs.experimentcreation;

import com.bmhs.experimentcreation.CreationModels.ExperimentTree;
import com.bmhs.experimentcreation.CreationModels.PlanNode;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

@Component
public class ExperimentTreeValidator {
    private static final Set<String> VAGUE_TASKS = Set.of("学习", "了解", "熟悉", "掌握", "研究");
    private static final Set<String> VALIDATION_TYPES = Set.of("manual", "command", "test", "agent");

    public void validate(ExperimentTree tree, int durationMinutes) {
        validate(tree, durationMinutes, Map.of());
    }

    public void validate(ExperimentTree tree, int durationMinutes, Map<String, Object> intent) {
        List<String> errors = new ArrayList<>();
        if (tree == null || tree.nodes() == null) {
            fail(List.of("计划中没有节点"));
        }
        boolean project = "0.2".equals(tree.schemaVersion());
        if (!project && !"0.1".equals(tree.schemaVersion())) errors.add("计划协议版本不受支持");
        if (blankOrLong(tree.title(), 150)) errors.add("实验名称长度不合法");
        if (tree.purpose() == null || tree.purpose().isEmpty() || tree.purpose().size() > 8
                || tree.purpose().stream().anyMatch(item -> item == null || item.isBlank())) {
            errors.add("实验目的不能为空且最多 8 项");
        }
        if (tree.nodes().isEmpty()) errors.add("实验流程至少需要 1 个节点");
        if (tree.nodes().size() > 80) errors.add("实验流程最多允许 80 个节点");

        Map<String, PlanNode> byKey = new HashMap<>();
        int roots = 0;
        long totalMinutes = 0;
        for (PlanNode node : tree.nodes()) {
            if (node == null) {
                errors.add("节点不能为空");
                continue;
            }
            if (node.key() == null || node.key().isBlank()) {
                errors.add("节点 key 不能为空");
                continue;
            }
            if (!node.key().matches("^[a-z0-9][a-z0-9-]{0,29}$")) errors.add("节点 key 格式不合法: " + node.key());
            if (byKey.put(node.key(), node) != null) errors.add("节点 key 重复: " + node.key());
            if (node.parentKey() == null) roots++;
            else if (node.parentKey().isBlank()) errors.add("parentKey 为空白时必须使用 null: " + node.key());
            if (node.depth() < 0 || node.depth() > 8) errors.add("节点深度必须在 0–8 之间: " + node.key());
            if (blankOrLong(node.stage(), 150)) errors.add("节点阶段长度不合法: " + node.key());
            if (blankOrLong(node.title(), 150)) errors.add("节点名称长度不合法: " + node.key());
            if (node.description() == null || node.description().isBlank()) errors.add("节点说明不能为空: " + node.key());
            if (node.estimatedMinutes() <= 0 || node.estimatedMinutes() > 1440) {
                errors.add("单节点预计工时必须在 1–1440 分钟之间: " + node.key());
            }
            if (!(project ? "open" : "all_prerequisites_completed").equals(node.unlockRule())) {
                errors.add("节点解锁规则不受支持: " + node.key());
            }
            if (!"all_tasks_completed".equals(node.completionRule())) {
                errors.add("节点完成规则不受支持: " + node.key());
            }
            if (node.prerequisiteKeys() == null) {
                errors.add("节点前置列表不能为空: " + node.key());
            }
            totalMinutes += node.estimatedMinutes();
            if (node.tasks() == null || node.tasks().isEmpty()) {
                errors.add("每个节点至少需要一个可执行任务: " + node.key());
            } else {
                node.tasks().forEach(task -> {
                    if (task == null) {
                        errors.add("任务不能为空: " + node.key());
                        return;
                    }
                    String title = task.title() == null ? "" : task.title().trim();
                    boolean vague = VAGUE_TASKS.stream().anyMatch(word ->
                            title.equals(word) || title.startsWith(word + " ") || title.startsWith(word));
                    if (title.length() < 2 || title.length() > 200 || vague) {
                        errors.add("任务必须是具体动作: " + node.key());
                    }
                    if (task.description() == null || task.description().length() < 2) {
                        errors.add("任务说明不能为空: " + node.key());
                    }
                    if (task.validationType() == null || !VALIDATION_TYPES.contains(task.validationType())) {
                        errors.add("任务验收类型不受支持: " + node.key());
                    }
                });
            }
            if (node.acceptanceCriteria() == null || node.acceptanceCriteria().isEmpty()) {
                errors.add("每个节点必须包含可核验的验收准则: " + node.key());
            } else {
                node.acceptanceCriteria().forEach(criterion -> {
                    if (criterion == null || blankOrLong(criterion.criterion(), 500)
                            || blankOrLong(criterion.expectedEvidence(), 1000)
                            || criterion.verificationMethod() == null
                            || !Set.of("static_code", "test_artifact", "manual_demo")
                            .contains(criterion.verificationMethod())) {
                        errors.add("节点验收准则格式不合法: " + node.key());
                    }
                });
            }
        }
        if (roots != 1) errors.add("实验树必须且只能有一个根节点");

        for (PlanNode node : byKey.values()) {
            if (node.parentKey() == null) {
                if (node.depth() != 0) errors.add("根节点深度必须为 0");
                if (!project && node.prerequisiteKeys() != null && !node.prerequisiteKeys().isEmpty()) {
                    errors.add("根节点不能有前置节点");
                }
                continue;
            }
            PlanNode parent = byKey.get(node.parentKey());
            if (parent == null) {
                errors.add("父节点不存在: " + node.parentKey());
            } else if (node.depth() != parent.depth() + 1) {
                errors.add("节点深度与父节点不一致: " + node.key());
            }
            if (project) {
                if (parent != null && !parent.prerequisiteKeys().contains(node.key())) {
                    errors.add("汇合节点缺少子成果: " + node.key());
                }
            } else if (node.prerequisiteKeys() == null
                    || node.prerequisiteKeys().size() != 1
                    || !node.parentKey().equals(node.prerequisiteKeys().get(0))) {
                errors.add("节点前置必须且只能指向 parentKey: " + node.key());
            }
        }

        if (project) validateWorkflow(byKey, intent, errors);
        detectCycles(byKey, errors);
        if (totalMinutes <= 0) errors.add("节点预计工时必须大于零");
        if (!errors.isEmpty()) fail(errors);
    }

    // A strict topological order rules out cycles without imposing that order on navigation.
    private void validateWorkflow(Map<String, PlanNode> nodes, Map<String, Object> intent, List<String> errors) {
        Map<String, Integer> order = new HashMap<>();
        Set<Integer> used = new HashSet<>();
        Set<String> languages = confirmedLanguages(intent);
        for (PlanNode node : nodes.values()) {
            if (node.tasks() == null || node.tasks().isEmpty() || node.tasks().get(0) == null) continue;
            Map<String, Object> config = node.tasks().get(0).validationConfig();
            if (config == null || !"shared".equals(config.get("workspace"))
                    || !(config.get("guide") instanceof Map<?, ?> guide)
                    || !(guide.get("template") instanceof String template)
                    || !Set.of("python-function", "python-program", "java-method", "java-program",
                               "project-module", "integration-test").contains(template)
                    || !(config.get("order") instanceof Number rank)
                    || rank.doubleValue() != rank.intValue() || rank.intValue() < 1
                    || rank.intValue() > nodes.size() || !used.add(rank.intValue())) {
                errors.add("缺少有效的共享项目模板或开发顺序: " + node.key());
                continue;
            }
            validateGuide(node.key(), guide, languages, errors);
            order.put(node.key(), rank.intValue());
        }
        for (PlanNode node : nodes.values()) {
            Set<String> seen = new HashSet<>();
            for (String key : node.prerequisiteKeys()) {
                if (!seen.add(key) || !order.containsKey(key)
                        || order.get(key) >= order.getOrDefault(node.key(), 0)) {
                    errors.add("验收依赖重复、缺失或顺序冲突: " + node.key());
                }
            }
        }
    }

    private Set<String> confirmedLanguages(Map<String, Object> intent) {
        Set<String> result = new HashSet<>();
        if (intent == null || !(intent.get("constraints") instanceof Map<?, ?> constraints)
                || !(constraints.get("required_stack") instanceof List<?> stack)) return result;
        String text = stack.toString().toLowerCase(Locale.ROOT);
        for (String language : List.of("python", "java", "javascript", "typescript", "kotlin", "go", "c#")) {
            if (Pattern.compile("(?<![a-z0-9])" + Pattern.quote(language) + "(?![a-z0-9])")
                    .matcher(text).find()) result.add(language);
        }
        return result;
    }

    private void validateGuide(String key, Map<?, ?> guide, Set<String> languages, List<String> errors) {
        String template = guide.get("template") instanceof String s ? s : "";
        String file = guide.get("file") instanceof String s ? s : "";
        String entry = guide.get("entry") instanceof String s ? s : "";
        String concept = guide.get("concept") instanceof String s ? s : "";
        String phase = guide.get("phase") instanceof String s ? s : "";
        if (!Set.of("design", "setup", "implement", "integrate", "verify").contains(phase)
                || entry.isBlank() || entry.length() > 160 || concept.isBlank() || concept.length() > 160
                || file.isBlank() || file.length() > 240 || file.matches(".*[\\\\:*?\"<>|\\p{Cntrl}].*")
                || java.util.Arrays.stream(file.split("/", -1)).anyMatch(part -> part.isBlank()
                    || part.trim().equals(".") || part.trim().equals(".."))) {
            errors.add("节点模板路径或入口不合法: " + key);
            return;
        }
        String lowerFile = file.toLowerCase(Locale.ROOT);
        String templateLanguage = template.startsWith("python-") ? "python" : template.startsWith("java-") ? "java" : "";
        if ((!templateLanguage.isEmpty() && !lowerFile.endsWith(templateLanguage.equals("python") ? ".py" : ".java"))
                || (templateLanguage.equals("python") && entry.matches("(?s).*(\\b(public|private|protected|static)\\s+|\\.java\\b).*"))
                || (templateLanguage.equals("java") && entry.matches("(?s).*(\\bdef\\s+|\\.py\\b).*"))) {
            errors.add("节点 template、file 或 entry 冲突: " + key + " " + template + " " + file);
        }
        Map<String, String> extensions = Map.of(".py", "python", ".java", "java", ".js", "javascript",
                ".ts", "typescript", ".kt", "kotlin", ".go", "go", ".cs", "c#");
        String fileLanguage = extensions.entrySet().stream().filter(e -> lowerFile.endsWith(e.getKey()))
                .map(Map.Entry::getValue).findFirst().orElse("");
        for (String language : List.of(templateLanguage, fileLanguage)) {
            if (!language.isEmpty() && !languages.isEmpty() && !languages.contains(language)) {
                errors.add("节点 " + key + " 的 template/file 使用 " + language + "，期望已确认技术栈 " + languages);
            }
        }
    }

    private void detectCycles(Map<String, PlanNode> byKey, List<String> errors) {
        for (PlanNode node : byKey.values()) {
            Set<String> path = new HashSet<>();
            PlanNode cursor = node;
            while (cursor != null && cursor.parentKey() != null && !cursor.parentKey().isBlank()) {
                if (!path.add(cursor.key())) {
                    errors.add("节点父子关系存在环路");
                    return;
                }
                cursor = byKey.get(cursor.parentKey());
            }
        }
    }

    private void fail(List<String> errors) {
        throw new ApiException(HttpStatus.BAD_GATEWAY, "INVALID_EXPERIMENT_TREE", String.join("；", errors));
    }

    private boolean blankOrLong(String value, int maximum) {
        return value == null || value.isBlank() || value.length() > maximum;
    }
}
