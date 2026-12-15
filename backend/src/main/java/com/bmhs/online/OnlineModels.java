package com.bmhs.online;

import com.bmhs.online.template.OnlineTemplateModels.Template;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

public final class OnlineModels {
    private OnlineModels() {}
    public record ClassRequest(long courseId, @NotBlank @Size(max=150) String name) {}
    public record MembersRequest(java.util.List<Long> studentIds) {}
    public record PublicationRequest(long classId, @NotBlank @Size(max=150) String title,
            @NotBlank @Size(max=20000) String requirements, @NotNull String deadline,
            @NotNull Template template, Long experimentId, java.util.Map<String,String> nodeMapping) {}
    public record SaveRequest(int baseVersion, @NotBlank String clientRequestId,
            @NotBlank String filePath, @NotNull @Size(max=100000) String content) {}
    public record RunRequest(@NotBlank String filePath, @NotNull @Size(max=100000) String content,
            java.util.List<Object> args) {}
    public record RecheckRequest(int baseVersion, @NotBlank String clientRequestId) {}
}

