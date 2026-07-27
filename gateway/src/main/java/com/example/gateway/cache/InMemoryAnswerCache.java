package com.example.gateway.cache;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;

import java.util.LinkedHashMap;
import java.util.Map;

/** Bounded development cache; production cluster mode replaces it with Redis. */
@Component
@ConditionalOnProperty(
        name = "gateway.distributed.enabled",
        havingValue = "false",
        matchIfMissing = true)
public class InMemoryAnswerCache implements AnswerCache {
    private final Map<String, Map<String, Object>> entries = new LinkedHashMap<>();

    @Override
    public synchronized Mono<Void> put(
            Map<String, Object> request,
            Map<String, Object> response) {
        String key = CacheKeys.exactQuery(request);
        if (key == null || response == null || Boolean.TRUE.equals(response.get("fallback"))) {
            return Mono.empty();
        }
        if (entries.size() >= 500) {
            entries.remove(entries.keySet().iterator().next());
        }
        entries.put(key, new LinkedHashMap<>(response));
        return Mono.empty();
    }

    @Override
    public synchronized Mono<Map<String, Object>> get(Map<String, Object> request) {
        String key = CacheKeys.exactQuery(request);
        Map<String, Object> value = key == null ? null : entries.get(key);
        return value == null ? Mono.empty() : Mono.just(new LinkedHashMap<>(value));
    }
}
