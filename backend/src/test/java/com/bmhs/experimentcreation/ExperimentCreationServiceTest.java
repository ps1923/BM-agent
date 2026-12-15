package com.bmhs.experimentcreation;

import com.bmhs.course.CourseRepository;
import com.bmhs.experimentcreation.CreationModels.ConfirmedIntent;
import com.bmhs.experimentcreation.CreationModels.ConfigurationRequest;
import com.bmhs.experimentcreation.CreationModels.Difficulty;
import com.bmhs.experimentcreation.CreationModels.ExperimentTree;
import com.bmhs.experimentcreation.CreationModels.PlanResponse;
import com.bmhs.experimentcreation.CreationModels.PositionedNode;
import com.bmhs.experimentcreation.CreationModels.PositionedTask;
import com.bmhs.experimentcreation.CreationModels.StudentIntentEnvelope;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.mockito.Mockito.doThrow;
import org.mockito.ArgumentCaptor;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.times;

class ExperimentCreationServiceTest {
    private CreationRepository repository;
    private CourseRepository courseRepository;
    private HarnessGateway harness;
    private ExperimentTreeValidator validator;
    private TreeLayoutService layout;
    private CreationTransactions transactions;
    private ExperimentCreationService service;

    @BeforeEach
    void setUp() {
        repository = mock(CreationRepository.class);
        courseRepository = mock(CourseRepository.class);
        harness = mock(HarnessGateway.class);
        validator = mock(ExperimentTreeValidator.class);
        layout = mock(TreeLayoutService.class);
        transactions = mock(CreationTransactions.class);
        service = new ExperimentCreationService(repository, courseRepository, harness, validator, layout, transactions);
    }

    @Test
    void plannerReceivesOnlyTheConfirmedIntentContract() {
        ConfirmedIntent confirmed = new ConfirmedIntent(
                "0.1", "a".repeat(64), "2026-09-11T00:00:00Z",
                Map.of("raw_request", "原始需求", "observable_outcome", "可验收成果"));
        var session = new CreationRepository.SessionRecord(
                "session-1", 7L, "configured", null, confirmed, 2,
                confirmed.intentHash(), 180, Difficulty.NORMAL, null, null, null);
        ExperimentTree tree = new ExperimentTree("0.1", "实验", List.of("完成成果"), List.of());
        List<PositionedNode> positioned = List.of();
        PlanResponse stored = new PlanResponse("plan-1", 1, confirmed.intentHash(), "实验", List.of("完成成果"), positioned);

        when(transactions.snapshot("session-1", 7L)).thenReturn(session);
        when(harness.generateTree(confirmed, 180, Difficulty.NORMAL)).thenReturn(tree);
        when(layout.layout(tree)).thenReturn(positioned);
        when(transactions.savePlan(eq(session), eq("实验"), eq(List.of("完成成果")), eq(positioned)))
                .thenReturn(stored);

        service.generatePlan("session-1", 7L);

        verify(harness).generateTree(confirmed, 180, Difficulty.NORMAL);
        verify(harness, never()).clarify(any(), any(), anyBoolean());
    }

    @Test
    void repeatedPlanRequestReturnsStoredPlanWithoutCallingHarnessAgain() {
        ConfirmedIntent confirmed = new ConfirmedIntent(
                "0.1", "d".repeat(64), "2026-09-11T00:00:00Z", Map.of("raw_request", "目标"));
        List<PositionedNode> nodes = List.of();
        PlanResponse stored = new PlanResponse("plan-1", 1, confirmed.intentHash(), "实验", List.of("成果"), nodes);
        var session = new CreationRepository.SessionRecord("session-ready", 7L, "plan_ready", null,
                confirmed, 2, confirmed.intentHash(), 180, Difficulty.NORMAL, null, null, stored);
        when(transactions.snapshot("session-ready", 7L)).thenReturn(session);

        PlanResponse result = service.generatePlan("session-ready", 7L);

        assertSame(stored, result);
        verify(harness, never()).generateTree(any(), anyInt(), any());
        verify(transactions, never()).savePlan(any(), any(), any(), any());
    }

    @Test
    void concurrentPlanRetriesShareOneHarnessGeneration() throws Exception {
        ConfirmedIntent confirmed = new ConfirmedIntent(
                "0.1", "e".repeat(64), "2026-09-11T00:00:00Z", Map.of("raw_request", "目标"));
        var configured = new CreationRepository.SessionRecord("session-concurrent", 7L, "configured", null,
                confirmed, 2, confirmed.intentHash(), 180, Difficulty.NORMAL, null, null, null);
        List<PositionedNode> nodes = List.of();
        PlanResponse stored = new PlanResponse("plan-2", 1, confirmed.intentHash(), "实验", List.of("成果"), nodes);
        var planReady = new CreationRepository.SessionRecord("session-concurrent", 7L, "plan_ready", null,
                confirmed, 2, confirmed.intentHash(), 180, Difficulty.NORMAL, null, null, stored);
        ExperimentTree tree = new ExperimentTree("0.1", "实验", List.of("成果"), List.of());
        CountDownLatch harnessStarted = new CountDownLatch(1);
        CountDownLatch releaseHarness = new CountDownLatch(1);
        CountDownLatch retryCallingService = new CountDownLatch(1);
        AtomicReference<Thread> retryWorker = new AtomicReference<>();
        AtomicInteger workerNumber = new AtomicInteger();
        when(transactions.snapshot("session-concurrent", 7L)).thenReturn(configured, planReady);
        when(harness.generateTree(confirmed, 180, Difficulty.NORMAL)).thenAnswer(invocation -> {
            harnessStarted.countDown();
            assertTrue(releaseHarness.await(2, TimeUnit.SECONDS));
            return tree;
        });
        when(layout.layout(tree)).thenReturn(nodes);
        when(transactions.savePlan(eq(configured), eq("实验"), eq(List.of("成果")), eq(nodes))).thenReturn(stored);

        ExecutorService executor = Executors.newFixedThreadPool(2, runnable -> {
            Thread worker = new Thread(runnable);
            if (workerNumber.incrementAndGet() == 2) retryWorker.set(worker);
            return worker;
        });
        try {
            Future<PlanResponse> first = executor.submit(() -> service.generatePlan("session-concurrent", 7L));
            assertTrue(harnessStarted.await(2, TimeUnit.SECONDS));
            Future<PlanResponse> retry = executor.submit(() -> {
                retryCallingService.countDown();
                return service.generatePlan("session-concurrent", 7L);
            });
            assertTrue(retryCallingService.await(2, TimeUnit.SECONDS));
            long waitDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);
            while (retryWorker.get().getState() != Thread.State.WAITING
                    && System.nanoTime() < waitDeadline) {
                Thread.sleep(1);
            }
            assertEquals(Thread.State.WAITING, retryWorker.get().getState(),
                    "retry should be waiting on the in-flight plan generation");
            verify(transactions, times(1)).snapshot("session-concurrent", 7L);

            releaseHarness.countDown();

            assertSame(stored, first.get(2, TimeUnit.SECONDS));
            assertSame(stored, retry.get(2, TimeUnit.SECONDS));
            verify(harness, times(1)).generateTree(confirmed, 180, Difficulty.NORMAL);
            verify(transactions, times(1)).savePlan(eq(configured), eq("实验"), eq(List.of("成果")), eq(nodes));
        } finally {
            releaseHarness.countDown();
            executor.shutdownNow();
        }
    }

    @Test
    void retryingSameConfigurationDoesNotInvalidateReadyPlan() {
        ConfirmedIntent confirmed = new ConfirmedIntent(
                "0.1", "f".repeat(64), "2026-09-11T00:00:00Z", Map.of("raw_request", "目标"));
        PlanResponse plan = new PlanResponse("plan-3", 1, confirmed.intentHash(), "实验", List.of("成果"), List.of());
        var session = new CreationRepository.SessionRecord("session-configured", 7L, "plan_ready", null,
                confirmed, 2, confirmed.intentHash(), 180, Difficulty.NORMAL, null, null, plan);
        when(repository.lock("session-configured", 7L)).thenReturn(session);

        var result = service.configure("session-configured", 7L, new ConfigurationRequest(0, 3, Difficulty.NORMAL));

        assertEquals("plan_ready", result.status());
        assertSame(plan, result.plan());
        verify(repository, never()).configure(any(), anyInt(), any());
    }

    @Test
    void requirementHarnessCannotConfirmWithoutTheConfirmationEndpoint() {
        var session = new CreationRepository.SessionRecord(
                "session-2", 7L, "direction_discussion", null, null, 0,
                null, null, null, null, null, null);
        StudentIntentEnvelope roleViolation = new StudentIntentEnvelope(
                "0.1", "confirmed", "已确认", Map.of("raw_request", "目标"),
                Map.of(), List.of(), List.of(), null);

        when(transactions.snapshot("session-2", 7L)).thenReturn(session);
        when(harness.clarify("目标", null, false)).thenReturn(roleViolation);

        assertThrows(ApiException.class, () -> service.sendDirectionMessage("session-2", 7L, "目标"));
        verify(transactions).persistUserTurn(session, "目标");
        verify(transactions, never()).saveDirectionTurn(any(), any(), any());
    }

    @Test
    void draftListingUsesOnlyRepositorySessionsOwnedByTheAuthenticatedUser() {
        var intent = new StudentIntentEnvelope("0.1", "needs_clarification", "你想完成什么？",
                Map.of("raw_request", "做一个待办应用"), Map.of(), List.of(), List.of(),
                new CreationModels.NextQuestion("功能范围", "你希望支持哪些功能？", "text", List.of(), "决定实验的首批节点"));
        var session = new CreationRepository.SessionRecord("draft-1", 7L, "direction_discussion",
                intent, null, 1, null, null, null, null, null, null);
        when(repository.findDrafts(7L)).thenReturn(List.of(new CreationRepository.DraftRecord(
                session, "2026-10-22T10:00:00.000000")));

        var drafts = service.listDrafts(7L);

        assertEquals(1, drafts.size());
        assertEquals("draft-1", drafts.get(0).sessionId());
        assertEquals("做一个待办应用", drafts.get(0).title());
        assertEquals("2026-10-22T10:00:00.000000", drafts.get(0).updatedAt());
        verify(repository).findDrafts(7L);
    }

    @Test
    void messageReadingPassesAuthenticatedOwnerToRepository() {
        var transcript = List.of(new CreationModels.ConversationMessage(
                "user", "我想学习 Django", "2026-10-22T10:00:00.000000"));
        when(repository.findMessages("draft-1", 7L)).thenReturn(transcript);

        assertEquals(transcript, service.getMessages("draft-1", 7L));
        verify(repository).findMessages("draft-1", 7L);
    }

    @Test
    void materializationFailureNeverMarksTheDraftAccepted() {
        ConfirmedIntent confirmed = new ConfirmedIntent(
                "0.1", "b".repeat(64), "2026-09-11T00:00:00Z",
                Map.of("raw_request", "目标", "observable_outcome", "成果"));
        PositionedTask task = new PositionedTask(null, "创建结构", "建立结构", "manual", Map.of());
        PositionedNode node = new PositionedNode("root", null, 0, "阶段一", "根节点", "节点说明",
                30, List.of(task, task, task), java.math.BigDecimal.ZERO, java.math.BigDecimal.ZERO);
        PlanResponse plan = new PlanResponse("plan-1", 1, confirmed.intentHash(), "实验",
                List.of("实验目的"), List.of(node));
        var session = new CreationRepository.SessionRecord(
                "session-3", 7L, "plan_ready", null, confirmed, 1, confirmed.intentHash(),
                180, Difficulty.NORMAL, null, null, plan);

        when(repository.lock("session-3", 7L)).thenReturn(session);
        when(repository.insertExperiment(anyLong(), any(), any(), any(), any(), anyInt(), any()))
                .thenReturn(10L);
        when(repository.insertStage(10L, "阶段一", 0)).thenReturn(20L);
        when(repository.insertNode(eq(10L), eq(20L), eq(null), eq(node), eq(0))).thenReturn(30L);
        doThrow(new RuntimeException("simulated write failure"))
                .when(repository).insertTask(eq(10L), eq(30L), any(), eq(0));

        assertThrows(RuntimeException.class,
                () -> service.materialize("session-3", 7L, "stable-key"));
        verify(repository, never()).finishMaterialization(any(), any(), any(), anyLong());
    }

    @Test
    void projectDependenciesAreSavedAfterBothNodesExistInAcceptanceDirection() {
        var confirmed = new ConfirmedIntent("0.1", "c".repeat(64), "2026-12-15T00:00:00Z",
                Map.of("observable_outcome", "成果"));
        var root = new PositionedNode("root", null, List.of("part"), "open", "all_tasks_completed",
                0, "联调", "完整程序", "集成", 10, List.of(), null, null, null);
        var part = new PositionedNode("part", "root", List.of(), "open", "all_tasks_completed",
                1, "实现", "函数", "函数实现", 10, List.of(), null, null, null);
        var plan = new PlanResponse("plan-2", 1, confirmed.intentHash(), "实验", List.of("目的"), List.of(root, part));
        when(repository.lock("project", 7L)).thenReturn(new CreationRepository.SessionRecord(
                "project", 7L, "plan_ready", null, confirmed, 1, confirmed.intentHash(),
                180, Difficulty.NORMAL, null, null, plan));
        when(repository.insertExperiment(anyLong(), any(), any(), any(), any(), anyInt(), any())).thenReturn(10L);
        when(repository.insertNode(eq(10L), any(), any(), eq(root), eq(0))).thenReturn(31L);
        when(repository.insertNode(eq(10L), any(), eq(31L), eq(part), eq(1))).thenReturn(32L);
        service.materialize("project", 7L, "stable-key");
        verify(repository).insertDependency(10L, 32L, 31L);
        verify(repository, never()).insertDependency(10L, 31L, 32L);
    }

    @Test
    void materializationReturnsPersistedTaskIdsAndReplayReadsTheSameMaterializedExperiment() {
        ConfirmedIntent confirmed = new ConfirmedIntent(
                "0.1", "c".repeat(64), "2026-09-11T00:00:00Z",
                Map.of("raw_request", "目标", "observable_outcome", "成果"));
        PositionedTask plannedTask = new PositionedTask(null, "创建结构", "建立结构", "manual", Map.of());
        PositionedNode plannedNode = new PositionedNode("root", null, 0, "阶段一", "根节点", "节点说明",
                30, List.of(plannedTask), java.math.BigDecimal.ZERO, java.math.BigDecimal.ZERO);
        PlanResponse plan = new PlanResponse("plan-1", 1, confirmed.intentHash(), "实验",
                List.of("实验目的"), List.of(plannedNode));
        var session = new CreationRepository.SessionRecord(
                "session-4", 7L, "plan_ready", null, confirmed, 1, confirmed.intentHash(),
                180, Difficulty.NORMAL, null, null, plan);
        var replaySession = new CreationRepository.SessionRecord(
                "session-4", 7L, "materialized", null, confirmed, 1, confirmed.intentHash(),
                180, Difficulty.NORMAL, "stable-key", 10L, plan);
        PositionedTask persistedTask = new PositionedTask(44L, plannedTask.title(), plannedTask.description(),
                plannedTask.validationType(), plannedTask.validationConfig());
        PositionedNode persistedNode = new PositionedNode("root", null, 0, "阶段一", "根节点", "节点说明",
                30, List.of(persistedTask), java.math.BigDecimal.ZERO, java.math.BigDecimal.ZERO, 30L);
        var materialized = new CreationModels.MaterializedExperiment(10L, "实验", "实验目的", "普通", 180,
                List.of(persistedNode));

        when(repository.lock("session-4", 7L)).thenReturn(session, replaySession);
        when(repository.insertExperiment(anyLong(), any(), any(), any(), any(), anyInt(), any())).thenReturn(10L);
        when(repository.insertStage(10L, "阶段一", 0)).thenReturn(20L);
        when(repository.insertNode(eq(10L), eq(20L), eq(null), eq(plannedNode), eq(0))).thenReturn(30L);
        when(courseRepository.findExperiment(10L, 7L)).thenReturn(materialized);

        var first = service.materialize("session-4", 7L, "stable-key");
        var replay = service.materialize("session-4", 7L, "stable-key");

        assertEquals(44L, first.nodes().get(0).tasks().get(0).taskId());
        assertEquals(first, replay);
        verify(courseRepository, org.mockito.Mockito.times(2)).findExperiment(10L, 7L);
        verify(repository).insertTask(eq(10L), eq(30L), any(), eq(0));
        verify(repository).finishMaterialization("session-4", "plan-1", "stable-key", 10L);
    }

    @Test
    void confirmationSealsTheVisibleIntentWithoutCallingHarnessAgain() {
        Map<String, Object> visibleIntent = Map.of(
                "raw_request", "创建学习画布", "observable_outcome", "可拖动并查看节点详情");
        StudentIntentEnvelope ready = new StudentIntentEnvelope(
                "0.1", "ready_for_confirmation", "请确认", visibleIntent,
                Map.of("observable_outcome", "explicit"), List.of(), List.of(), null);
        var session = new CreationRepository.SessionRecord(
                "session-4", 7L, "direction_ready", ready, null, 1,
                null, null, null, null, null, null);
        when(repository.lock("session-4", 7L)).thenReturn(session);

        ConfirmedIntent confirmed = service.confirmDirection("session-4", 7L);

        assertEquals(visibleIntent, confirmed.intent());
        verify(harness, never()).clarify(any(), any(), anyBoolean());
        ArgumentCaptor<ConfirmedIntent> saved = ArgumentCaptor.forClass(ConfirmedIntent.class);
        verify(repository).confirmDirection(eq("session-4"), any(), saved.capture(), eq(confirmed.intentHash()));
        assertEquals(visibleIntent, saved.getValue().intent());
    }
}
