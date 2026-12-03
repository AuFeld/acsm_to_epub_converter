FROM alpine:3.23 AS builder

RUN apk add g++ pugixml-dev openssl-dev curl-dev libzip-dev make bash git

WORKDIR /usr/src

RUN git clone https://forge.soutade.fr/soutade/libgourou.git \
 && cd libgourou \
 && git clone https://forge.soutade.fr/soutade/uPDFParser.git lib/updfparser \
 && cd lib/updfparser \
 && make BUILD_STATIC=1 BUILD_SHARED=0 \
 && cd ../.. \
 && make BUILD_STATIC=1

FROM alpine:3.23

RUN apk add --no-cache libcurl libzip pugixml libstdc++

COPY --from=builder /usr/src/libgourou/utils/acsmdownloader \
  /usr/src/libgourou/utils/adept_activate \
  /usr/src/libgourou/utils/adept_remove \
  /usr/local/bin/

WORKDIR /work

ENTRYPOINT ["/bin/sh"]
