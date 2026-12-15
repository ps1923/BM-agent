package com.bmhs.online;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Assumptions;
import java.sql.DriverManager;
import java.util.Set;
import java.util.HashSet;
import static org.junit.jupiter.api.Assertions.*;

class OnlineMySqlIntegrationTest {
    @Test void migratedOnlineLabSchemaAndIdempotencyIndexesExist() throws Exception {
        String url=System.getenv("ONLINE_MYSQL_URL");
        Assumptions.assumeTrue(url!=null && !url.isBlank(),
                "configure an isolated ONLINE_MYSQL_URL after applying the migration");
        String user=System.getenv().getOrDefault("ONLINE_MYSQL_USER","bm_app");
        String password=System.getenv().getOrDefault("ONLINE_MYSQL_PASSWORD","");
        try(var connection=DriverManager.getConnection(url,user,password);
            var statement=connection.createStatement();
            var result=statement.executeQuery("""
                SELECT TABLE_NAME FROM information_schema.TABLES
                WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME LIKE 'online_%'
                """)) {
            Set<String> tables=new HashSet<>();
            while(result.next()) tables.add(result.getString(1));
            assertTrue(tables.containsAll(Set.of("online_classes","online_class_members",
                    "online_template_versions","online_publications","online_node_bindings",
                    "online_test_cases","online_projects","online_project_files","online_snapshots",
                    "online_snapshot_files","online_jobs","online_case_results","online_node_progress")));
        }
        try(var connection=DriverManager.getConnection(url,user,password);
            var statement=connection.createStatement();
            var result=statement.executeQuery("""
                SELECT TABLE_NAME, INDEX_NAME, GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS columns_list
                FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA=DATABASE() AND INDEX_NAME IN
                    ('uq_online_project','uq_online_snapshot_version','uq_online_snapshot_request')
                GROUP BY TABLE_NAME, INDEX_NAME
                """)) {
            var indexes=new java.util.HashMap<String,String>();
            while(result.next()) indexes.put(result.getString("INDEX_NAME"),result.getString("columns_list"));
            assertEquals("publication_id,student_id",indexes.get("uq_online_project"));
            assertEquals("project_id,version_no",indexes.get("uq_online_snapshot_version"));
            assertEquals("project_id,request_id",indexes.get("uq_online_snapshot_request"));
        }
    }
}
