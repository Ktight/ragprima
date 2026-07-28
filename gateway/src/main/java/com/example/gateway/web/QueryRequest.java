package com.example.gateway.web;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Public gateway request contract. Tenant identity is intentionally absent:
 * it is derived exclusively from the verified JWT claim.
 */
public record QueryRequest(
        @NotBlank(message = "question must not be blank")
        @Size(max = 4096, message = "question must not exceed 4096 characters")
        String question,

        @JsonProperty("session_id")
        @Size(max = 128, message = "session_id must not exceed 128 characters")
        String sessionId,

        @Size(max = 20, message = "filters may contain at most 20 entries")
        Map<String, Object> filters
) {
    public Map<String, Object> toPayload() {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("question", question.strip());
        if (sessionId != null && !sessionId.isBlank()) {
            payload.put("session_id", sessionId.strip());
        }
        if (filters != null && !filters.isEmpty()) {
            payload.put("filters", new LinkedHashMap<>(filters));
        }
        return payload;
    }
}
