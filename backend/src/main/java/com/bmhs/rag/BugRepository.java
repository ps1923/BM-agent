package com.bmhs.rag;

import com.bmhs.experimentcreation.ApiException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.sql.Timestamp;
import java.util.List;

@Repository
public class BugRepository {
    private final JdbcTemplate jdbc;

    public BugRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Transactional
    public RagModels.BugCaseView create(long runId, long studentId, RagModels.BugRequest request) {
        RunContext context = findRunContext(runId, studentId);
        return insert(context, runId, studentId, request);
    }

    @Transactional
    public RagModels.BugCaseView createForGitRun(long runId, long studentId, RagModels.BugRequest request) {
        RunContext context = findGitRunContext(runId, studentId);
        return insert(context, runId, studentId, request);
    }

    private RagModels.BugCaseView insert(RunContext context, long runId, long studentId, RagModels.BugRequest request) {
        if (request.nodeId() != null && !nodeBelongs(context.experimentId(), request.nodeId())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "NODE_NOT_IN_EXPERIMENT", "节点不属于当前实验");
        }
        KeyHolder keys = new GeneratedKeyHolder();
        jdbc.update(connection -> {
            PreparedStatement statement = connection.prepareStatement("""
                    INSERT INTO bug_cases
                      (experiment_id, run_id, node_id, course_id, student_id, title, problem, solution, technology_stack)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, Statement.RETURN_GENERATED_KEYS);
            statement.setLong(1, context.experimentId());
            statement.setLong(2, runId);
            if (request.nodeId() == null) statement.setObject(3, null);
            else statement.setLong(3, request.nodeId());
            if (context.courseId() == null) statement.setObject(4, null);
            else statement.setLong(4, context.courseId());
            statement.setLong(5, studentId);
            statement.setString(6, request.title().trim());
            statement.setString(7, request.problem().trim());
            statement.setString(8, request.solution() == null ? null : request.solution().trim());
            statement.setString(9, normalizeStack(request.technologyStack()));
            return statement;
        }, keys);
        return findById(requiredKey(keys));
    }

    public List<RagModels.BugCaseView> findVisibleForStudent(long studentId) {
        return jdbc.query("""
                SELECT b.id, b.experiment_id, b.run_id, b.node_id, b.course_id, b.student_id,
                       b.title, b.problem, b.solution, b.technology_stack, b.status, b.visibility, b.vector_status,
                       b.chroma_document_id, b.created_at, b.updated_at
                FROM bug_cases b
                WHERE b.student_id = ?
                   OR (b.status = 'approved' AND EXISTS (
                       SELECT 1 FROM course_experiment_assignments a
                       JOIN courses c ON c.id = a.course_id AND c.status = 'active'
                       JOIN course_members m ON m.course_id = c.id AND m.student_id = ? AND m.status = 'active'
                       WHERE a.experiment_id = b.experiment_id AND a.status = 'published'))
                ORDER BY b.updated_at DESC
                """, this::toView, studentId, studentId);
    }

    public List<RagModels.RagExperimentView> findRagExperimentsForStudent(long studentId) {
        return jdbc.query("""
                SELECT DISTINCT e.id, e.name,
                  (SELECT MIN(a.course_id) FROM course_experiment_assignments a
                   JOIN course_members m ON m.course_id = a.course_id AND m.student_id = ? AND m.status = 'active'
                   JOIN courses c ON c.id = a.course_id AND c.status = 'active'
                   WHERE a.experiment_id = e.id AND a.status = 'published') AS course_id
                FROM experiments e
                WHERE e.status <> 'archived' AND (
                  e.creator_id = ? OR EXISTS (
                    SELECT 1 FROM course_experiment_assignments a
                    JOIN course_members m ON m.course_id = a.course_id AND m.student_id = ? AND m.status = 'active'
                    JOIN courses c ON c.id = a.course_id AND c.status = 'active'
                    WHERE a.experiment_id = e.id AND a.status = 'published'
                  )
                ) ORDER BY e.name, e.id
                """, (rs, rowNum) -> new RagModels.RagExperimentView(
                rs.getLong("id"), rs.getString("name"), rs.getObject("course_id", Long.class)),
                studentId, studentId, studentId);
    }

    public List<RagModels.RagExperimentView> findRagExperimentsForTeacher(long teacherId) {
        return jdbc.query("""
                SELECT DISTINCT e.id, e.name,
                  (SELECT MIN(a.course_id) FROM course_experiment_assignments a
                   JOIN courses c ON c.id = a.course_id AND c.teacher_id = ? AND c.status = 'active'
                   WHERE a.experiment_id = e.id AND a.status = 'published') AS course_id
                FROM experiments e
                WHERE e.status <> 'archived' AND (
                  EXISTS (SELECT 1 FROM course_experiment_assignments a
                    JOIN courses c ON c.id = a.course_id AND c.teacher_id = ? AND c.status = 'active'
                    WHERE a.experiment_id = e.id AND a.status = 'published') OR
                  (NOT EXISTS (SELECT 1 FROM course_experiment_assignments a
                    WHERE a.experiment_id = e.id AND a.status = 'published') AND EXISTS (
                    SELECT 1 FROM experiment_reviewers er
                    JOIN courses c ON c.id = er.course_id AND c.teacher_id = ? AND c.status = 'active'
                    JOIN course_members m ON m.course_id = c.id AND m.status = 'active'
                    WHERE er.experiment_id = e.id AND er.teacher_id = ? AND e.creator_id = m.student_id
                  ))
                ) ORDER BY e.name, e.id
                """, (rs, rowNum) -> new RagModels.RagExperimentView(
                rs.getLong("id"), rs.getString("name"), rs.getObject("course_id", Long.class)),
                teacherId, teacherId, teacherId, teacherId);
    }

    public void assertStudentCanAccessExperiment(long studentId, long experimentId) {
        Integer found = jdbc.query("""
                SELECT 1 FROM experiments e WHERE e.id = ? AND e.status <> 'archived' AND (
                  e.creator_id = ? OR EXISTS (
                    SELECT 1 FROM course_experiment_assignments a
                    JOIN courses c ON c.id = a.course_id AND c.status = 'active'
                    JOIN course_members m ON m.course_id = c.id AND m.student_id = ? AND m.status = 'active'
                    WHERE a.experiment_id = e.id AND a.status = 'published'
                  )
                )
                """, rs -> rs.next() ? 1 : null, experimentId, studentId, studentId);
        if (found == null) throw new ApiException(HttpStatus.FORBIDDEN, "EXPERIMENT_FORBIDDEN", "无权检索该实验的 Bug 记忆");
    }

    public void assertNodeBelongsToExperiment(long nodeId, long experimentId) {
        if (!nodeBelongs(experimentId, nodeId)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "NODE_NOT_IN_EXPERIMENT", "所选节点不属于该实验");
        }
    }

    public void assertTeacherCanSearchExperiment(long teacherId, long experimentId) {
        assertTeacherCanReviewExperiment(teacherId, experimentId, null);
    }

    public RagModels.BugCaseView findApprovedForExperimentAsTeacher(long bugCaseId, long experimentId) {
        List<RagModels.BugCaseView> rows = jdbc.query("""
                SELECT id, experiment_id, run_id, node_id, course_id, student_id,
                       title, problem, solution, technology_stack, status, visibility, vector_status,
                       chroma_document_id, created_at, updated_at
                FROM bug_cases WHERE id = ? AND experiment_id = ? AND status = 'approved'
                """, this::toView, bugCaseId, experimentId);
        if (rows.isEmpty()) throw new ApiException(HttpStatus.NOT_FOUND, "BUG_CASE_NOT_FOUND", "实验记忆不存在或未审核");
        return rows.get(0);
    }

    public List<RagModels.BugCaseView> findForTeacher(long teacherId, long courseId) {
        assertTeacherOwnsCourse(teacherId, courseId);
        return jdbc.query("""
                SELECT b.id, b.experiment_id, b.run_id, b.node_id, b.course_id, b.student_id,
                       b.title, b.problem, b.solution, b.technology_stack, b.status, b.visibility, b.vector_status,
                       b.chroma_document_id, b.created_at, b.updated_at
                FROM bug_cases b
                WHERE b.course_id = ? ORDER BY b.updated_at DESC
                """, this::toView, courseId);
    }

    public RagModels.BugCaseView findById(long bugCaseId) {
        List<RagModels.BugCaseView> rows = jdbc.query("""
                SELECT id, experiment_id, run_id, node_id, course_id, student_id,
                       title, problem, solution, technology_stack, status, visibility, vector_status,
                       chroma_document_id, created_at, updated_at
                FROM bug_cases WHERE id = ?
                """, this::toView, bugCaseId);
        if (rows.isEmpty()) throw new ApiException(HttpStatus.NOT_FOUND, "BUG_CASE_NOT_FOUND", "Bug 案例不存在");
        return rows.get(0);
    }

    public RagModels.BugCaseView findVisibleByStudent(long bugCaseId, long studentId) {
        List<RagModels.BugCaseView> rows = jdbc.query("""
                SELECT b.id, b.experiment_id, b.run_id, b.node_id, b.course_id, b.student_id,
                       b.title, b.problem, b.solution, b.technology_stack, b.status, b.visibility, b.vector_status,
                       b.chroma_document_id, b.created_at, b.updated_at
                FROM bug_cases b
                WHERE b.id = ? AND (b.student_id = ? OR
                  (b.status = 'approved' AND EXISTS (
                    SELECT 1 FROM course_experiment_assignments a
                    JOIN courses c ON c.id = a.course_id AND c.status = 'active'
                    JOIN course_members m ON m.course_id = c.id AND m.student_id = ? AND m.status = 'active'
                    WHERE a.experiment_id = b.experiment_id AND a.status = 'published')))
                """, this::toView, bugCaseId, studentId, studentId);
        if (rows.isEmpty()) throw new ApiException(HttpStatus.NOT_FOUND, "BUG_CASE_NOT_FOUND", "Bug 案例不存在或无权访问");
        return rows.get(0);
    }

    public RagModels.BugCaseView findApprovedForExperiment(long bugCaseId, long experimentId) {
        List<RagModels.BugCaseView> rows = jdbc.query("""
                SELECT b.id, b.experiment_id, b.run_id, b.node_id, b.course_id, b.student_id,
                       b.title, b.problem, b.solution, b.technology_stack, b.status, b.visibility, b.vector_status,
                       b.chroma_document_id, b.created_at, b.updated_at
                FROM bug_cases b
                WHERE b.id = ? AND b.experiment_id = ? AND b.status = 'approved'
                """, this::toView, bugCaseId, experimentId);
        if (rows.isEmpty()) {
            throw new ApiException(HttpStatus.NOT_FOUND, "BUG_CASE_NOT_FOUND", "实验记忆不存在或无权访问");
        }
        return rows.get(0);
    }


    public List<RagModels.BugCaseView> findForExperimentForTeacher(long teacherId, long experimentId) {
        assertTeacherCanReviewExperiment(teacherId, experimentId, null);
        return jdbc.query("""
                SELECT b.id, b.experiment_id, b.run_id, b.node_id, b.course_id, b.student_id,
                       b.title, b.problem, b.solution, b.technology_stack, b.status, b.visibility, b.vector_status,
                       b.chroma_document_id, b.created_at, b.updated_at
                FROM bug_cases b
                WHERE b.experiment_id = ? AND (
                  b.course_id IN (SELECT c.id FROM courses c
                                  JOIN course_experiment_assignments a ON a.course_id = c.id
                                  WHERE c.teacher_id = ? AND c.status = 'active'
                                    AND a.experiment_id = b.experiment_id AND a.status = 'published') OR
                  (b.course_id IS NULL AND EXISTS (SELECT 1 FROM experiment_reviewers er
                                                    JOIN courses rc ON rc.id = er.course_id AND rc.status = 'active'
                                                    JOIN course_members rm ON rm.course_id = rc.id AND rm.status = 'active'
                                                    JOIN experiments re ON re.id = er.experiment_id AND re.creator_id = rm.student_id
                                                    WHERE er.experiment_id = b.experiment_id AND er.teacher_id = ?
                                                      AND rc.teacher_id = ?)
                   AND NOT EXISTS (SELECT 1 FROM course_experiment_assignments ca
                                   WHERE ca.experiment_id = b.experiment_id AND ca.status = 'published'))
                ) ORDER BY b.updated_at DESC
                """, this::toView, experimentId, teacherId, teacherId, teacherId);
    }

    @Transactional
    public RagModels.BugCaseView review(long bugCaseId, long teacherId, RagModels.BugReviewRequest request) {
        RagModels.BugCaseView bug = findById(bugCaseId);
        assertTeacherCanReviewExperiment(teacherId, bug.experimentId(), bug.courseId());
        String status = request.decision();
        String visibility = "approved".equals(status) ? "course" : "personal";
        // Delete by deterministic ID even when an upsert may have timed out before storing its ID in MySQL.
        boolean cleanupRequired = "rejected".equals(status);
        jdbc.update("""
                UPDATE bug_cases SET status = ?, visibility = ?,
                  chroma_document_id = IF(?, chroma_document_id, NULL),
                  vector_status = IF(?, 'failed', 'not_indexed'),
                  vector_index_attempts = 0, vector_index_retry_at = NULL
                WHERE id = ?
                """,
                status, visibility, cleanupRequired, cleanupRequired, bugCaseId);
        jdbc.update("INSERT INTO bug_case_reviews (bug_case_id, teacher_id, decision, feedback) VALUES (?, ?, ?, ?)",
                bugCaseId, teacherId, status, request.feedback());
        return findById(bugCaseId);
    }

    public boolean markVectorIndexSucceeded(long bugCaseId, String documentId) {
        return jdbc.update("""
                UPDATE bug_cases SET vector_status = 'indexed', chroma_document_id = ?,
                  vector_index_attempts = 0, vector_index_retry_at = NULL
                WHERE id = ? AND status = 'approved'
                """, documentId, bugCaseId) == 1;
    }

    public boolean markVectorIndexFailed(long bugCaseId) {
        return jdbc.update("""
                UPDATE bug_cases
                SET vector_status = 'failed', chroma_document_id = NULL,
                    vector_index_retry_at = CASE WHEN vector_index_attempts < 5
                      THEN TIMESTAMPADD(SECOND, LEAST(300 * POW(2, vector_index_attempts), 86400), UTC_TIMESTAMP(6))
                      ELSE NULL END,
                    vector_index_attempts = vector_index_attempts + 1
                WHERE id = ? AND status = 'approved' AND vector_index_attempts < 6
                """, bugCaseId) == 1;
    }

    public List<RagModels.BugCaseView> findApprovedNeedingIndex(int limit) {
        int boundedLimit = Math.max(1, Math.min(limit, 50));
        return jdbc.query("""
                SELECT id, experiment_id, run_id, node_id, course_id, student_id,
                       title, problem, solution, technology_stack, status, visibility, vector_status,
                       chroma_document_id, created_at, updated_at
                FROM bug_cases
                WHERE status = 'approved' AND vector_status <> 'indexed'
                  AND vector_index_attempts < 6
                  AND (vector_index_retry_at IS NULL OR vector_index_retry_at <= UTC_TIMESTAMP(6))
                ORDER BY COALESCE(vector_index_retry_at, created_at), id
                LIMIT ?
                """, this::toView, boundedLimit);
    }

    public List<RagModels.BugCaseView> findRejectedNeedingVectorCleanup(int limit) {
        int boundedLimit = Math.max(1, Math.min(limit, 50));
        return jdbc.query("""
                SELECT id, experiment_id, run_id, node_id, course_id, student_id,
                       title, problem, solution, technology_stack, status, visibility, vector_status,
                       chroma_document_id, created_at, updated_at
                FROM bug_cases
                WHERE status = 'rejected' AND vector_status = 'failed' AND chroma_document_id IS NOT NULL
                  AND vector_index_attempts < 6
                  AND (vector_index_retry_at IS NULL OR vector_index_retry_at <= UTC_TIMESTAMP(6))
                ORDER BY COALESCE(vector_index_retry_at, updated_at), id
                LIMIT ?
                """, this::toView, boundedLimit);
    }

    public boolean markRejectedVectorCleanupSucceeded(long bugCaseId) {
        return jdbc.update("""
                UPDATE bug_cases SET vector_status = 'not_indexed', chroma_document_id = NULL,
                  vector_index_attempts = 0, vector_index_retry_at = NULL
                WHERE id = ? AND status = 'rejected' AND vector_status = 'failed'
                """, bugCaseId) == 1;
    }

    public void markRejectedVectorPendingCleanup(long bugCaseId) {
        jdbc.update("""
                UPDATE bug_cases SET vector_status = 'failed', chroma_document_id = CONCAT('bug-', id),
                  vector_index_attempts = 0, vector_index_retry_at = NULL
                WHERE id = ? AND status = 'rejected'
                """, bugCaseId);
    }

    public void markRejectedVectorCleanupFailed(long bugCaseId) {
        jdbc.update("""
                UPDATE bug_cases
                SET vector_index_retry_at = CASE WHEN vector_index_attempts < 5
                      THEN TIMESTAMPADD(SECOND, LEAST(300 * POW(2, vector_index_attempts), 86400), UTC_TIMESTAMP(6))
                      ELSE NULL END,
                    vector_index_attempts = vector_index_attempts + 1
                WHERE id = ? AND status = 'rejected' AND vector_status = 'failed'
                  AND chroma_document_id IS NOT NULL AND vector_index_attempts < 6
                """, bugCaseId);
    }

    public Long findCourseIdForRun(long runId, long studentId) {
        List<Long> rows = jdbc.query("""
                SELECT a.course_id
                FROM experiment_runs r
                JOIN course_experiment_assignments a ON a.experiment_id = r.experiment_id AND a.status = 'published'
                JOIN course_members m ON m.course_id = a.course_id AND m.student_id = r.student_id AND m.status = 'active'
                WHERE r.id = ? AND r.student_id = ? AND EXISTS (
                  SELECT 1 FROM courses c WHERE c.id = a.course_id AND c.status = 'active')
                LIMIT 1
                """, (rs, rowNum) -> rs.getLong(1), runId, studentId);
        return rows.isEmpty() ? null : rows.get(0);
    }

    private RunContext findRunContext(long runId, long studentId) {
        List<RunContext> rows = jdbc.query("""
                SELECT r.experiment_id,
                  (SELECT a.course_id FROM course_experiment_assignments a
                   JOIN course_members m ON m.course_id = a.course_id AND m.student_id = r.student_id AND m.status = 'active'
                   WHERE a.experiment_id = r.experiment_id AND a.status = 'published' LIMIT 1) AS course_id
                FROM experiment_runs r WHERE r.id = ? AND r.student_id = ?
                """, (rs, rowNum) -> new RunContext(rs.getLong("experiment_id"), rs.getObject("course_id", Long.class)),
                runId, studentId);
        if (rows.isEmpty()) throw new ApiException(HttpStatus.NOT_FOUND, "RUN_NOT_FOUND", "运行实例不存在");
        return rows.get(0);
    }

    private RunContext findGitRunContext(long runId, long studentId) {
        List<RunContext> rows = jdbc.query("""
                SELECT r.experiment_id,
                  (SELECT a.course_id FROM course_experiment_assignments a
                   JOIN course_members m ON m.course_id = a.course_id AND m.student_id = r.student_id AND m.status = 'active'
                   JOIN courses c ON c.id = a.course_id AND c.status = 'active'
                   WHERE a.experiment_id = r.experiment_id AND a.status = 'published' LIMIT 1) AS course_id
                FROM experiment_runs r
                JOIN git_repositories gr ON gr.run_id = r.id AND gr.experiment_id = r.experiment_id
                WHERE r.id = ? AND r.student_id = ? AND r.execution_mode = 'git' AND gr.status = 'ready'
                """, (rs, rowNum) -> new RunContext(rs.getLong("experiment_id"), rs.getObject("course_id", Long.class)),
                runId, studentId);
        if (rows.isEmpty()) throw new ApiException(HttpStatus.NOT_FOUND, "RUN_NOT_FOUND", "Git 运行实例不存在或尚未就绪");
        return rows.get(0);
    }

    private void assertTeacherOwnsCourse(long teacherId, long courseId) {
        Integer found = jdbc.query("SELECT 1 FROM courses WHERE id = ? AND teacher_id = ? AND status = 'active'",
                rs -> rs.next() ? 1 : null, courseId, teacherId);
        if (found == null) throw new ApiException(HttpStatus.FORBIDDEN, "COURSE_FORBIDDEN", "无权访问该课程案例");
    }

    private void assertTeacherCanReviewExperiment(long teacherId, long experimentId, Long courseId) {
        Integer found;
        if (courseId != null) {
            found = jdbc.query("""
                    SELECT 1 FROM courses c JOIN course_experiment_assignments a ON a.course_id = c.id
                    WHERE c.id = ? AND c.teacher_id = ? AND c.status = 'active'
                      AND a.experiment_id = ? AND a.status = 'published'
                    """, rs -> rs.next() ? 1 : null, courseId, teacherId, experimentId);
        } else {
            found = jdbc.query("""
                    SELECT 1 WHERE EXISTS (
                      SELECT 1 FROM course_experiment_assignments a JOIN courses c ON c.id = a.course_id
                      WHERE a.experiment_id = ? AND a.status = 'published'
                        AND c.teacher_id = ? AND c.status = 'active'
                    ) OR (
                      NOT EXISTS (SELECT 1 FROM course_experiment_assignments a
                                  WHERE a.experiment_id = ? AND a.status = 'published') AND
                      EXISTS (SELECT 1 FROM experiment_reviewers er
                              JOIN courses rc ON rc.id = er.course_id AND rc.status = 'active'
                              JOIN course_members rm ON rm.course_id = rc.id AND rm.status = 'active'
                              JOIN experiments re ON re.id = er.experiment_id AND re.creator_id = rm.student_id
                              WHERE er.experiment_id = ? AND er.teacher_id = ? AND rc.teacher_id = ?)
                    )
                    """, rs -> rs.next() ? 1 : null, experimentId, teacherId, experimentId, experimentId, teacherId, teacherId);
        }
        if (found == null) throw new ApiException(HttpStatus.FORBIDDEN, "EXPERIMENT_REVIEW_FORBIDDEN", "无权审核该实验的 Bug 记忆");
    }

    private boolean nodeBelongs(long experimentId, long nodeId) {
        Integer found = jdbc.query("SELECT 1 FROM experiment_nodes WHERE id = ? AND experiment_id = ?",
                rs -> rs.next() ? 1 : null, nodeId, experimentId);
        return found != null;
    }

    private RagModels.BugCaseView toView(java.sql.ResultSet rs, int rowNum) throws java.sql.SQLException {
        return new RagModels.BugCaseView(rs.getLong("id"), rs.getLong("experiment_id"), rs.getLong("run_id"),
                rs.getObject("node_id", Long.class), rs.getObject("course_id", Long.class), rs.getLong("student_id"),
                rs.getString("title"), rs.getString("problem"), rs.getString("solution"), rs.getString("technology_stack"), rs.getString("status"),
                rs.getString("visibility"), rs.getString("vector_status"), rs.getString("chroma_document_id"),
                rs.getTimestamp("created_at").toInstant(), rs.getTimestamp("updated_at").toInstant());
    }

    private String normalizeStack(String technologyStack) {
        return technologyStack == null || technologyStack.isBlank() ? null : technologyStack.trim();
    }

    private long requiredKey(KeyHolder keys) {
        Number key = keys.getKey();
        if (key == null) throw new IllegalStateException("数据库未返回 Bug 案例主键");
        return key.longValue();
    }

    private record RunContext(long experimentId, Long courseId) {}
}
