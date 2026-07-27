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
        byte[] bytes = props.getAuth().getSecret().getBytes(StandardCharsets.UTF_8);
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
        return new AuthContext(
                c.getSubject(),
                c.get("tenantId", String.class),
                plan == null ? "free" : plan);
    }

    public record AuthContext(String userId, String tenantId, String plan) {}
}
