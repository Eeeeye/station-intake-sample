FROM mcr.microsoft.com/playwright:v1.62.1-noble AS deps
WORKDIR /check
COPY --chmod=0644 qa/package.json qa/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY --chown=pwuser:pwuser tools/browser.cjs tools/browser.cjs
COPY --chown=pwuser:pwuser examples/leads.csv examples/leads.csv
ENV INTAKE_PORT=8080
USER pwuser
CMD ["node","tools/browser.cjs"]
