package com.example.gateway.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/** 网关自定义配置绑定 (application.yml 的 gateway.* )。 */
@Component("ragGatewayProperties")
@ConfigurationProperties(prefix = "gateway")
public class GatewayProperties {

    private Upstream upstream = new Upstream();
    private Auth auth = new Auth();
    private Quota quota = new Quota();
    private Resilience resilience = new Resilience();
    private HealthCheck healthCheck = new HealthCheck();
    private Distributed distributed = new Distributed();

    public static class Upstream {
        private String primary = "http://127.0.0.1:8000";
        private String secondary = "http://127.0.0.1:8001";
        private String healthPath = "/health";
        private String queryPath = "/query";
        private String agentPath = "/agent/query";
        private String internalToken = "";

        public String getPrimary() { return primary; }
        public void setPrimary(String v) { this.primary = v; }
        public String getSecondary() { return secondary; }
        public void setSecondary(String v) { this.secondary = v; }
        public String getHealthPath() { return healthPath; }
        public void setHealthPath(String v) { this.healthPath = v; }
        public String getQueryPath() { return queryPath; }
        public void setQueryPath(String v) { this.queryPath = v; }
        public String getAgentPath() { return agentPath; }
        public void setAgentPath(String v) { this.agentPath = v; }
        public String getInternalToken() { return internalToken; }
        public void setInternalToken(String v) { this.internalToken = v; }
    }

    public static class Auth {
        private boolean enabled = true;
        private String secret = "";

        public boolean isEnabled() { return enabled; }
        public void setEnabled(boolean v) { this.enabled = v; }
        public String getSecret() { return secret; }
        public void setSecret(String v) { this.secret = v; }
    }

    public static class Quota {
        private int freeQps = 2;
        private int proQps = 20;

        public int getFreeQps() { return freeQps; }
        public void setFreeQps(int v) { this.freeQps = v; }
        public int getProQps() { return proQps; }
        public void setProQps(int v) { this.proQps = v; }
    }

    public static class Resilience {
        private float failureRateThreshold = 50;
        private float slowCallRateThreshold = 80;
        private long slowCallDurationMs = 2000;
        private long waitInOpenStateMs = 5000;
        private int slidingWindowSize = 10;
        private int bulkheadMaxConcurrent = 50;

        public float getFailureRateThreshold() { return failureRateThreshold; }
        public void setFailureRateThreshold(float v) { this.failureRateThreshold = v; }
        public float getSlowCallRateThreshold() { return slowCallRateThreshold; }
        public void setSlowCallRateThreshold(float v) { this.slowCallRateThreshold = v; }
        public long getSlowCallDurationMs() { return slowCallDurationMs; }
        public void setSlowCallDurationMs(long v) { this.slowCallDurationMs = v; }
        public long getWaitInOpenStateMs() { return waitInOpenStateMs; }
        public void setWaitInOpenStateMs(long v) { this.waitInOpenStateMs = v; }
        public int getSlidingWindowSize() { return slidingWindowSize; }
        public void setSlidingWindowSize(int v) { this.slidingWindowSize = v; }
        public int getBulkheadMaxConcurrent() { return bulkheadMaxConcurrent; }
        public void setBulkheadMaxConcurrent(int v) { this.bulkheadMaxConcurrent = v; }
    }

    public static class HealthCheck {
        private long intervalMs = 5000;
        public long getIntervalMs() { return intervalMs; }
        public void setIntervalMs(long v) { this.intervalMs = v; }
    }

    public static class Distributed {
        private boolean enabled = false;
        private String keyPrefix = "ragprima:gateway";
        private long redisTimeoutMs = 500;
        private long cacheTtlSeconds = 300;

        public boolean isEnabled() { return enabled; }
        public void setEnabled(boolean v) { this.enabled = v; }
        public String getKeyPrefix() { return keyPrefix; }
        public void setKeyPrefix(String v) { this.keyPrefix = v; }
        public long getRedisTimeoutMs() { return redisTimeoutMs; }
        public void setRedisTimeoutMs(long v) { this.redisTimeoutMs = v; }
        public long getCacheTtlSeconds() { return cacheTtlSeconds; }
        public void setCacheTtlSeconds(long v) { this.cacheTtlSeconds = v; }
    }

    public Upstream getUpstream() { return upstream; }
    public void setUpstream(Upstream v) { this.upstream = v; }
    public Auth getAuth() { return auth; }
    public void setAuth(Auth v) { this.auth = v; }
    public Quota getQuota() { return quota; }
    public void setQuota(Quota v) { this.quota = v; }
    public Resilience getResilience() { return resilience; }
    public void setResilience(Resilience v) { this.resilience = v; }
    public HealthCheck getHealthCheck() { return healthCheck; }
    public void setHealthCheck(HealthCheck v) { this.healthCheck = v; }
    public Distributed getDistributed() { return distributed; }
    public void setDistributed(Distributed v) { this.distributed = v; }
}
