package com.bmhs.online.template;

import java.util.List;
import java.util.Map;

public final class OnlineTemplateModels {
    private OnlineTemplateModels() {}
    public record Node(String key, String parentKey, List<String> prerequisiteKeys, String entry,
                       String title, String task, String concept, String file, String ruleId,
                       List<List<Object>> publicInputs) {}
    public record Manifest(String id, int version, String language, String environment,
                           Map<String, Object> parameters, List<Node> nodes) {}
    public record Template(Manifest manifest, Map<String, String> files) {}
}

