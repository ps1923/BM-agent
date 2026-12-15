package com.bmhs.course;

import com.bmhs.course.CourseModels.ExperimentSummary;
import org.mockito.ArgumentMatchers;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;

import java.util.List;
import java.sql.ResultSet;
import org.springframework.jdbc.core.ResultSetExtractor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class CourseRepositoryTest {
    @Test
    void readsAcceptanceEdgesSeparatelyFromCanvasParents() throws Exception {
        var header = mock(ResultSet.class);
        var root = mock(ResultSet.class);
        var leaf = mock(ResultSet.class);
        var edge = mock(ResultSet.class);
        when(header.getString("tree_version")).thenReturn("0.2");
        when(root.getLong("id")).thenReturn(11L);
        when(root.getString("sequence_code")).thenReturn("report");
        when(leaf.getLong("id")).thenReturn(12L);
        when(leaf.getString("sequence_code")).thenReturn("average");
        when(leaf.getString("parent_key")).thenReturn("report");
        when(edge.next()).thenReturn(true, false);
        when(edge.getLong("to_node_id")).thenReturn(11L);
        when(edge.getString("sequence_code")).thenReturn("average");
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        when(jdbc.query(contains("FROM experiments e"), ArgumentMatchers.<RowMapper<?>>any(),
                eq(5L), eq(7L), eq(7L))).thenAnswer(call ->
                List.of(((RowMapper<?>) call.getArgument(1)).mapRow(header, 0)));
        when(jdbc.query(contains("FROM experiment_nodes n"), ArgumentMatchers.<RowMapper<?>>any(),
                eq(5L))).thenAnswer(call -> {
                    RowMapper<?> mapper = call.getArgument(1);
                    return List.of(mapper.mapRow(root, 0), mapper.mapRow(leaf, 1));
                });
        when(jdbc.query(contains("FROM node_dependencies"), ArgumentMatchers.<ResultSetExtractor<?>>any(),
                eq(5L))).thenAnswer(call -> ((ResultSetExtractor<?>) call.getArgument(1)).extractData(edge));
        var nodes = new CourseRepository(jdbc).findExperiment(5L, 7L).nodes();
        assertEquals("open", nodes.get(0).unlockRule());
        assertEquals(List.of("average"), nodes.get(0).prerequisiteKeys());
        assertEquals("report", nodes.get(1).parentKey());
        assertEquals(List.of(), nodes.get(1).prerequisiteKeys());
    }

    @Test
    void personalExperimentQueryFiltersByCreatorAndExcludesArchivedRecords() {
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        ExperimentSummary experiment = new ExperimentSummary(31L, "个人实验", "说明", "draft");
        when(jdbc.query(contains("WHERE creator_id = ? AND status <> 'archived' ORDER BY updated_at DESC"),
                ArgumentMatchers.<RowMapper<ExperimentSummary>>any(), eq(7L))).thenReturn(List.of(experiment));
        CourseRepository repository = new CourseRepository(jdbc);

        assertEquals(List.of(experiment), repository.findExperimentsCreatedBy(7L));
        verify(jdbc).query(contains("WHERE creator_id = ? AND status <> 'archived' ORDER BY updated_at DESC"),
                ArgumentMatchers.<RowMapper<ExperimentSummary>>any(), eq(7L));
    }
}
