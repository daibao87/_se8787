# 第一階段：用完整的 Rust 工具鏈編譯
FROM rust:1-slim-bookworm AS build
WORKDIR /src

# 先用空的程式編譯套件，這一層會被快取；之後只改 main.rs 就不必重新編譯套件
COPY Cargo.toml Cargo.lock ./
RUN mkdir src && echo 'fn main() {}' > src/main.rs && cargo build --release --locked && rm -r src

COPY src ./src
RUN touch src/main.rs && cargo build --release --locked

# 第二階段：只帶走執行檔，不含編譯器與原始碼
FROM debian:bookworm-slim
COPY --from=build /src/target/release/worker /usr/local/bin/worker
USER nobody
CMD ["worker"]
