package com.bmhs.online.template;

import com.google.gson.Gson;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;

import static com.bmhs.online.template.OnlineTemplateModels.*;

@Component
public class OnlineTemplateRegistry {
    private static final String ROOT = "online-templates/score-analysis/v1/";
    private final Gson gson = new Gson();

    public Template load(String key) {
        if (!"score-analysis".equals(key)) throw new IllegalArgumentException("未知模板");
        try {
            Manifest manifest = gson.fromJson(read(ROOT + "manifest.json"), Manifest.class);
            var files = new LinkedHashMap<String, String>();
            files.put("README.md", read(ROOT + "starter/README.md"));
            for (Node node : manifest.nodes()) files.put(node.file(), read(ROOT + "starter/" + node.file()));
            return new Template(manifest, files);
        } catch (IOException e) {
            throw new IllegalStateException("模板资源读取失败", e);
        }
    }

    private String read(String path) throws IOException {
        try (var stream = new ClassPathResource(path).getInputStream()) {
            return new String(stream.readAllBytes(), StandardCharsets.UTF_8);
        }
    }
}

