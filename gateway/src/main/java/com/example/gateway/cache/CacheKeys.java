package com.example.gateway.cache;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.Map;

final class CacheKeys {
    private CacheKeys() {
    }

    static String exactQuery(Map<String, Object> body) {
        Object question = body == null ? null : body.get("question");
        if (question == null) {
            return null;
        }
        Object tenant = body.get("tenant_id");
        String raw = String.valueOf(tenant) + "\u0000" + question;
        try {
            return HexFormat.of().formatHex(
                    MessageDigest.getInstance("SHA-256")
                            .digest(raw.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException impossible) {
            throw new IllegalStateException("SHA-256 is unavailable", impossible);
        }
    }
}
