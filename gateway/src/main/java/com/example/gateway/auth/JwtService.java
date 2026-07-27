package com.example.gateway.auth;

import com.example.gateway.config.GatewayProperties;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.springframework.stereotype.Service;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.util.Date;

/**
 * JWT 鉴权 (J1, bg §3.7)。HS256 对称密钥签发/校验, 携带 tenantId/plan/userId。
 * 生产可换非对称 + JWKS; 此处对称便于离线自测。
 */
@Service
public class JwtService {

    private final SecretKey key;

    public JwtService(GatewayProperties props) {
        String configured = props.getAuth().getSecret();
        if (props.getAuth().isEnabled() && (configured == null || configured.length() < 32)) {
            throw new IllegalStateException(
                    "GATEWAY_AUTH_SECRET must contain at least 32 characters when auth is enabled");
        }
        String secret = configured == null || configured.isBlank()
                ? "auth-disabled-placeholder-32-bytes" : configured;
        byte[] bytes = secret.getBytes(StandardCharsets.UTF_8);
        this.key = Keys.hmacShaKeyFor(bytes);
    }

    /** 签发 token (供测试/演示; 生产由独立鉴权中心签发)。 */
    public String issue(String userId, String tenantId, String plan, long ttlMs) {
        long now = System.currentTimeMillis();
        return Jwts.builder()
                .setSubject(userId)
                .claim("tenantId", tenantId)
                .claim("plan", plan)
                .setIssuedAt(new Date(now))
                .setExpiration(new Date(now + ttlMs))
                .signWith(key)
                .compact();
    }

    /** 校验并解析; 非法/过期抛异常。 */
    public AuthContext parse(String token) {
        Claims c = Jwts.parserBuilder().setSigningKey(key).build()
                .parseClaimsJws(token).getBody();
        String plan = c.get("plan", String.class);
        String tenantId = c.get("tenantId", String.class);
        if (tenantId == null || !tenantId.matches("^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")) {
            throw new IllegalArgumentException("JWT tenantId claim is missing or invalid");
        }
        return new AuthContext(
                c.getSubject(),
                tenantId,
                plan == null ? "free" : plan);
    }

    public record AuthContext(String userId, String tenantId, String plan) {}
}
