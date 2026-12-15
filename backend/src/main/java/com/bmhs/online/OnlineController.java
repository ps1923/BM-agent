package com.bmhs.online;

import com.bmhs.auth.AuthModels.AuthenticatedUser;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import static com.bmhs.online.OnlineModels.*;

@RestController
@RequestMapping("/api/online")
public class OnlineController {
    private final OnlinePublicationService publications;
    private final OnlineProjectService projects;
    private final OnlineRecheckService rechecks;
    public OnlineController(OnlinePublicationService publications, OnlineProjectService projects, OnlineRecheckService rechecks) {
        this.publications=publications; this.projects=projects; this.rechecks=rechecks;
    }
    @GetMapping("/templates") public Object templates(AuthenticatedUser u) {
        var t=publications.template(u,"score-analysis");
        return java.util.List.of(OnlineStore.map("id",t.manifest().id(),"version",t.manifest().version(),
                "language",t.manifest().language(),"environment",t.manifest().environment()));
    }
    @GetMapping("/templates/{key}") public Object template(AuthenticatedUser u,@PathVariable String key) {
        return publications.template(u,key);
    }
    @GetMapping("/classes") public Object classes(AuthenticatedUser u) { return publications.classes(u); }
    @PostMapping("/classes") public Object createClass(AuthenticatedUser u,@Valid @RequestBody ClassRequest r) {
        return OnlineStore.map("id",publications.createClass(u,r));
    }
    @GetMapping("/classes/{id}/members") public Object members(AuthenticatedUser u,@PathVariable long id) {
        return publications.members(u,id);
    }
    @PutMapping("/classes/{id}/members") public ResponseEntity<Void> setMembers(AuthenticatedUser u,@PathVariable long id,
            @RequestBody MembersRequest r) {
        publications.setMembers(u,id,r.studentIds()); return ResponseEntity.noContent().build();
    }
    @GetMapping("/publications") public Object list(AuthenticatedUser u) { return publications.list(u); }
    @GetMapping("/publications/{id}/tree") public Object tree(AuthenticatedUser u,@PathVariable long id) {
        return projects.tree(u,id);
    }
    @GetMapping("/experiments/{id}/publications") public Object linked(AuthenticatedUser u,@PathVariable long id) {
        return publications.linked(u,id);
    }
    @PostMapping("/publications") public Object create(AuthenticatedUser u,@Valid @RequestBody PublicationRequest r) {
        return OnlineStore.map("id",publications.create(u,r));
    }
    @GetMapping("/publications/{id}/config") public Object config(AuthenticatedUser u,@PathVariable long id) {
        return publications.draft(u,id);
    }
    @PutMapping("/publications/{id}") public ResponseEntity<Void> update(AuthenticatedUser u,@PathVariable long id,
            @Valid @RequestBody PublicationRequest r) {
        publications.updateDraft(u,id,r); return ResponseEntity.noContent().build();
    }
    @PostMapping("/publications/{id}/publish") public ResponseEntity<Void> publish(AuthenticatedUser u,@PathVariable long id) {
        publications.publish(u,id); return ResponseEntity.noContent().build();
    }
    @PostMapping("/publications/{id}/close") public ResponseEntity<Void> close(AuthenticatedUser u,@PathVariable long id) {
        publications.close(u,id,false); return ResponseEntity.noContent().build();
    }
    @PostMapping("/publications/{id}/archive") public ResponseEntity<Void> archive(AuthenticatedUser u,@PathVariable long id) {
        publications.close(u,id,true); return ResponseEntity.noContent().build();
    }
    @PostMapping("/publications/{id}/projects") public Object open(AuthenticatedUser u,@PathVariable long id) {
        return projects.view(u,projects.open(u,id));
    }
    @GetMapping("/projects/{id}") public Object project(AuthenticatedUser u,@PathVariable long id) {
        return projects.view(u,id);
    }
    @GetMapping("/projects/{id}/nodes/{key}") public Object node(AuthenticatedUser u,@PathVariable long id,@PathVariable String key) {
        var view=projects.view(u,id);
        return ((java.util.List<?>)view.get("nodes")).stream().filter(n->
            key.equals(((java.util.Map<?,?>)n).get("key"))).findFirst().orElseThrow(OnlineAccessService::missing);
    }
    @PostMapping("/projects/{id}/nodes/{key}/runs") public ResponseEntity<?> run(AuthenticatedUser u,@PathVariable long id,
            @PathVariable String key,@Valid @RequestBody RunRequest r) {
        return ResponseEntity.accepted().body(projects.run(u,id,key,r));
    }
    @PostMapping("/projects/{id}/nodes/{key}/submissions") public ResponseEntity<?> submit(AuthenticatedUser u,
            @PathVariable long id,@PathVariable String key,@Valid @RequestBody SaveRequest r) {
        return ResponseEntity.accepted().body(projects.submit(u,id,key,r));
    }
    @GetMapping("/projects/{id}/submissions") public Object history(AuthenticatedUser u,@PathVariable long id) {
        return projects.history(u,id);
    }
    @GetMapping("/snapshots/{id}") public Object snapshot(AuthenticatedUser u,@PathVariable long id) {
        return projects.snapshot(u,id);
    }
    @GetMapping("/jobs/{id}") public Object job(AuthenticatedUser u,@PathVariable long id) { return projects.job(u,id); }
    @PostMapping("/projects/{id}/rechecks") public ResponseEntity<?> recheck(AuthenticatedUser u,@PathVariable long id,
            @Valid @RequestBody RecheckRequest r) { return ResponseEntity.accepted().body(rechecks.start(u,id,r)); }
    @PostMapping("/jobs/{id}/retry") public ResponseEntity<?> retry(AuthenticatedUser u,@PathVariable long id,
            @Valid @RequestBody RecheckRequest r) { return ResponseEntity.accepted().body(rechecks.retry(u,id,r)); }
}

