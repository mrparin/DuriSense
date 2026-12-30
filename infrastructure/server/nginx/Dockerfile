FROM nginx:1.30.9-alpine
# For the certificate that is used until there is a real one.
RUN apk add --no-cache openssl
RUN rm /etc/nginx/conf.d/default.conf
COPY nginx.conf /etc/nginx/nginx.conf
COPY durisense.conf.template /etc/nginx/templates/
COPY --chmod=755 40-certificate.sh /docker-entrypoint.d/
