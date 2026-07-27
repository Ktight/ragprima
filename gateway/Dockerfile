FROM maven:3.9.9-eclipse-temurin-17 AS builder

WORKDIR /build
COPY pom.xml settings.xml ./
COPY src ./src
RUN mvn -s settings.xml -Dmaven.repo.local=/tmp/m2 -DskipTests package

FROM eclipse-temurin:17-jre AS runtime

WORKDIR /app
RUN apt-get update \
    && apt-get install --no-install-recommends -y curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10002 gateway
COPY --from=builder /build/target/rag-gateway-3.0.0.jar /app/gateway.jar
USER gateway
EXPOSE 8080
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=70", "-jar", "/app/gateway.jar"]
