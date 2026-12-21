# 构建上下文为产品仓库根目录，预先复制 Skill 的 scripts 目录到 vendor/test-platform-cli。
FROM python:3.12-slim
WORKDIR /srv
COPY vendor/test-platform-cli/ /tmp/tp/
RUN pip install --no-cache-dir /tmp/tp
COPY --chmod=0444 .test-platform.json ./
COPY app/ ./app/
USER 65532:65532
ENTRYPOINT ["tp", "run", "--"]
CMD ["python", "-m", "app"]
