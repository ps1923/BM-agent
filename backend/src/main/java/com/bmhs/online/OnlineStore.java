package com.bmhs.online;

import com.google.gson.Gson;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.stereotype.Repository;
import java.sql.Statement;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;

@Repository
public class OnlineStore {
    final JdbcTemplate db;
    final Gson gson = new Gson();
    public OnlineStore(JdbcTemplate db) { this.db = db; }

    public Map<String,Object> one(String sql, Object... args) {
        var rows = db.queryForList(sql, args);
        return rows.isEmpty() ? null : rows.get(0);
    }
    public List<Map<String,Object>> rows(String sql, Object... args) { return db.queryForList(sql,args); }
    public int update(String sql, Object... args) { return db.update(sql,args); }
    public long insert(String sql, Object... args) {
        var keys = new GeneratedKeyHolder();
        db.update(c -> {
            var s = c.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            for (int i=0;i<args.length;i++) s.setObject(i+1,args[i]);
            return s;
        }, keys);
        return Objects.requireNonNull(keys.getKey()).longValue();
    }
    public String json(Object value) { return gson.toJson(value); }
    public <T> T parse(Object value, Class<T> type) { return gson.fromJson(String.valueOf(value),type); }
    public static long id(Map<String,Object> row, String key) { return ((Number)row.get(key)).longValue(); }
    public static String hash(String value) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8))); }
        catch (Exception e) { throw new IllegalStateException(e); }
    }
    public static Map<String,Object> map(Object... pairs) {
        var m = new LinkedHashMap<String,Object>();
        for (int i=0;i<pairs.length;i+=2) m.put((String)pairs[i],pairs[i+1]);
        return m;
    }
}

