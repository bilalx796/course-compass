# Build context is the repo root (see docker-compose.yml and /.dockerignore).

# Stage 1: build the frontend. Until frontend/ exists, serve a placeholder page instead,
# so the stack runs before the frontend scaffold lands.
FROM node:22 AS build
WORKDIR /repo
COPY . .
RUN if [ -f frontend/package.json ]; then \
        cd frontend && npm ci && npm run build && mv dist /site; \
    else \
        cp -r nginx/placeholder /site; \
    fi

# Stage 2: serve it.
FROM nginx:1.27
RUN rm -f /etc/nginx/conf.d/default.conf
COPY --from=build /site /usr/share/nginx/html
COPY nginx/app-locations.conf nginx/http.conf.template nginx/https.conf.template /etc/nginx/compass/
COPY nginx/entrypoint.sh /compass-entrypoint.sh
RUN chmod +x /compass-entrypoint.sh
ENTRYPOINT ["/compass-entrypoint.sh"]
