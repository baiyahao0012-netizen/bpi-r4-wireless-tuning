/*
 * Minimal OBSS traffic tools for OpenWrt (busybox has no iperf3/python).
 *
 * Build:
 *   aarch64-openwrt-linux-musl-gcc -O2 -static -DUDP_RATE -o udp_rate obss_tools.c
 *   aarch64-openwrt-linux-musl-gcc -O2 -static -DTCP_RATE -o tcp_rate obss_tools.c
 *   aarch64-openwrt-linux-musl-gcc -O2 -static -DTCP_SINK -o tcp_sink obss_tools.c
 *
 * CLI (same shape as obss_flows.py):
 *   udp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC] [-n N]
 *   tcp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC]
 *   tcp_sink -l PORT
 */
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#define PKT 1400
static volatile sig_atomic_t stop;

static void on_sig(int s) { (void)s; stop = 1; }

static double now_s(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

static void sleep_until(double t)
{
    double d = t - now_s();
    if (d <= 0)
        return;
    struct timespec ts;
    ts.tv_sec = (time_t)d;
    ts.tv_nsec = (long)((d - ts.tv_sec) * 1e9);
    while (nanosleep(&ts, &ts) < 0 && errno == EINTR)
        ;
}

static int parse_ip(const char *s, struct in_addr *out)
{
    return s && inet_pton(AF_INET, s, out) == 1 ? 0 : -1;
}

#if defined(UDP_RATE)
int main(int argc, char **argv)
{
    const char *dst = NULL, *src = NULL;
    int port = 0, n = 1;
    double mbps = 1.0, secs = 10.0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-c") && i + 1 < argc) dst = argv[++i];
        else if (!strcmp(argv[i], "-p") && i + 1 < argc) port = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-b") && i + 1 < argc) mbps = atof(argv[++i]);
        else if (!strcmp(argv[i], "-t") && i + 1 < argc) secs = atof(argv[++i]);
        else if (!strcmp(argv[i], "-s") && i + 1 < argc) src = argv[++i];
        else if (!strcmp(argv[i], "-n") && i + 1 < argc) n = atoi(argv[++i]);
    }
    if (!dst || port <= 0 || mbps <= 0 || secs <= 0) {
        fprintf(stderr, "usage: udp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC] [-n N]\n");
        return 2;
    }
    struct sockaddr_in sa, bind_sa;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_port = htons((uint16_t)port);
    if (parse_ip(dst, &sa.sin_addr) < 0) return 2;
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) { perror("socket"); return 1; }
    if (src) {
        memset(&bind_sa, 0, sizeof(bind_sa));
        bind_sa.sin_family = AF_INET;
        if (parse_ip(src, &bind_sa.sin_addr) < 0) return 2;
        if (bind(fd, (struct sockaddr *)&bind_sa, sizeof(bind_sa)) < 0) {
            perror("bind"); return 1;
        }
    }
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    char buf[PKT];
    memset(buf, 0x5a, sizeof(buf));
    if (n < 1) n = 1;
    /* -n means n packets per burst; keep the aggregate bitrate fixed. */
    double interval = (PKT * (double)n * 8.0) / (mbps * 1e6);
    double end = now_s() + secs;
    double next = now_s();
    while (!stop && now_s() < end) {
        for (int k = 0; k < n; k++)
            sendto(fd, buf, sizeof(buf), 0, (struct sockaddr *)&sa, sizeof(sa));
        next += interval;
        sleep_until(next);
    }
    close(fd);
    return 0;
}
#elif defined(TCP_RATE)
int main(int argc, char **argv)
{
    const char *dst = NULL, *src = NULL;
    int port = 0;
    double mbps = 1.0, secs = 10.0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-c") && i + 1 < argc) dst = argv[++i];
        else if (!strcmp(argv[i], "-p") && i + 1 < argc) port = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-b") && i + 1 < argc) mbps = atof(argv[++i]);
        else if (!strcmp(argv[i], "-t") && i + 1 < argc) secs = atof(argv[++i]);
        else if (!strcmp(argv[i], "-s") && i + 1 < argc) src = argv[++i];
    }
    if (!dst || port <= 0 || mbps <= 0 || secs <= 0) {
        fprintf(stderr, "usage: tcp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC]\n");
        return 2;
    }
    struct sockaddr_in sa, bind_sa;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_port = htons((uint16_t)port);
    if (parse_ip(dst, &sa.sin_addr) < 0) return 2;
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) { perror("socket"); return 1; }
    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    if (src) {
        memset(&bind_sa, 0, sizeof(bind_sa));
        bind_sa.sin_family = AF_INET;
        if (parse_ip(src, &bind_sa.sin_addr) < 0) return 2;
        if (bind(fd, (struct sockaddr *)&bind_sa, sizeof(bind_sa)) < 0) {
            perror("bind"); return 1;
        }
    }
    if (connect(fd, (struct sockaddr *)&sa, sizeof(sa)) < 0) {
        perror("connect"); return 1;
    }
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    char buf[PKT];
    memset(buf, 0x5a, sizeof(buf));
    double interval = (PKT * 8.0) / (mbps * 1e6);
    double end = now_s() + secs;
    double next = now_s();
    while (!stop && now_s() < end) {
        ssize_t r = write(fd, buf, sizeof(buf));
        if (r <= 0) break;
        next += interval;
        sleep_until(next);
    }
    close(fd);
    return 0;
}
#elif defined(TCP_SINK)
int main(int argc, char **argv)
{
    int port = 0;
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "-l") && i + 1 < argc) port = atoi(argv[++i]);
    if (port <= 0) { fprintf(stderr, "usage: tcp_sink -l PORT\n"); return 2; }
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in sa;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_addr.s_addr = htonl(INADDR_ANY);
    sa.sin_port = htons((uint16_t)port);
    if (bind(fd, (struct sockaddr *)&sa, sizeof(sa)) < 0) { perror("bind"); return 1; }
    if (listen(fd, 8) < 0) { perror("listen"); return 1; }
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    char buf[65536];
    while (!stop) {
        int c = accept(fd, NULL, NULL);
        if (c < 0) { if (errno == EINTR) continue; break; }
        while (!stop) {
            ssize_t r = read(c, buf, sizeof(buf));
            if (r <= 0) break;
        }
        close(c);
    }
    close(fd);
    return 0;
}
#else
#error "define UDP_RATE, TCP_RATE or TCP_SINK"
#endif
