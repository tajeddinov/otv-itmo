FROM rockylinux/rockylinux:10.3

RUN dnf install -y iperf3 strace time iproute procps-ng grep \
    && dnf clean all

COPY benchmark.sh /lab/benchmark.sh
