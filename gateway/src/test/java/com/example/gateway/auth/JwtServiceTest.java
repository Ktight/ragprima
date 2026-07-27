package com.example.gateway.auth;

import com.example.gateway.config.GatewayProperties;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

/** J6: JWT 签发/校验/过期自测。 */
class JwtServiceTest {

    private JwtService service() {
        GatewayProperties p = new GatewayProperties();
        p.getAuth().setSecret("test-secret-key-that-is-long-enough-32-bytes!!");
        return new JwtService(p);
    }

    @Test
    void issueAndParseRoundTrip() {
        JwtService s = service();
        String token = s.issue("u1", "tenantA", "pro", 60_000);
        JwtService.AuthContext ctx = s.parse(token);
        assertEquals("u1", ctx.userId());
        assertEquals("tenantA", ctx.tenantId());
        assertEquals("pro", ctx.plan());
    }

    @Test
    void expiredTokenRejected() throws InterruptedException {
        JwtService s = service();
        String token = s.issue("u1", "tenantA", "free", 1);
        Thread.sleep(20);
        assertThrows(Exception.class, () -> s.parse(token));
    }

    @Test
    void tamperedTokenRejected() {
        JwtService s = service();
        String token = s.issue("u1", "tenantA", "free", 60_000) + "x";
        assertThrows(Exception.class, () -> s.parse(token));
    }

    @Test
    void missingTenantClaimRejected() {
        JwtService s = service();
        String token = s.issue("u1", null, "free", 60_000);
        assertThrows(Exception.class, () -> s.parse(token));
    }

    @Test
    void shortConfiguredSecretRejected() {
        GatewayProperties p = new GatewayProperties();
        p.getAuth().setSecret("too-short");
        assertThrows(IllegalStateException.class, () -> new JwtService(p));
    }
}
