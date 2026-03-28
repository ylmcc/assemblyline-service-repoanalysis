FROM cccs/assemblyline-v4-service-base:stable

ENV SERVICE_PATH repoanalysis.RepoAnalysis

USER root

# Install git for clone and bundle operations
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

USER assemblyline

WORKDIR /opt/al_service
COPY . .
