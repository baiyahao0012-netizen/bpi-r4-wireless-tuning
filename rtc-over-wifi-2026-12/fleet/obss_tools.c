/*
 * OBSS traffic tools for OpenWrt, aligned with the ns-3 simulation
 * generators (contrib/genai: service-defined-wifi-traffic-helper +
 * src/applications tgax-video-traffic / rta-tig-mobile-gaming /
 * three-gpp-http + OnOff).
 *
 * Build (musl cross gcc, see build_obss_tools.sh):
 *   aarch64-openwrt-linux-musl-gcc -O2 -static -DUDP_RATE -o udp_rate obss_tools.c -lm
 *   aarch64-openwrt-linux-musl-gcc -O2 -static -DTCP_RATE -o tcp_rate obss_tools.c -lm
 *   aarch64-openwrt-linux-musl-gcc -O2 -static -DTCP_SINK -o tcp_sink obss_tools.c -lm
 *   aarch64-openwrt-linux-musl-gcc -O2 -static -DUDP_SINK -o udp_sink obss_tools.c -lm
 *
 * CLI:
 *   udp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC] [-T TOS] [-M cbr|weibull|lev]
 *            [-n N]                (cbr: N datagrams of -P bytes per tick)
 *            [-P BYTES]            (cbr payload, default 1448 == sim bulk-send-size)
 *            [-K SHAPE]            (weibull frame-size shape, default 0.8099)
 *            [-I MS] [-Z BYTES]    (lev mean interarrival / mean packet size)
 *   tcp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC] [-T TOS]
 *   tcp_sink -l PORT
 *   udp_sink -l PORT
 *
 * Simulator semantics reproduced here:
 *  - weibull: TgaxVideoTraffic CUSTOM. Frame size ~ Weibull(scale, 0.8099)
 *    with scale = 6950 * rate/2Mbps, inter-frame interval = mean(frame)*8/rate
 *    (helper InstallTgaxVideo), frame bytes sent back-to-back as <=1472-byte
 *    UDP datagrams (sim does one Send per frame; IP fragments at MTU 1500).
 *  - lev: RtaTigMobileGaming CUSTOM. Interarrival ~ LEV(mean=I ms,
 *    sigma=max(1us, 2%)); packet size ~ LEV(mean=Z bytes, sigma=max(1B, 2%)),
 *    matching helper InstallGaming (location = mean - euler*scale).
 *  - cbr: OnOff/UDP classes (bulk 1448 B payload at the class rate).
 *  - TOS: -T sets IP_TOS and SO_PRIORITY=tos>>5, which reproduces the
 *    simulation's TOS->TID mapping (tos>>5; 0xc0->VO, 0xb8->VI, 0x70->BE).
 */
#include <arpa/inet.h>
#include <errno.h>
#include <math.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#define DATAGRAM_MAX 1472
#define EULER_MASCHERONI 0.5772156649015329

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

/* xorshift64* -- small, deterministic enough for traffic shaping. */
static uint64_t rng_state;
static void rng_seed(void)
{
    rng_state = ((uint64_t)getpid() << 32) ^ (uint64_t)(now_s() * 1e9);
    if (!rng_state)
        rng_state = 88172645463325252ull;
}
static double rng_u(void)
{
    rng_state ^= rng_state << 13;
    rng_state ^= rng_state >> 7;
    rng_state ^= rng_state << 17;
    /* (0,1): use 53 top bits, keep away from 0 and 1 */
    return ((double)(rng_state >> 11) + 0.5) / 9007199254740992.0;
}

static double weibull_sample(double scale, double shape)
{
    return scale * pow(-log(rng_u()), 1.0 / shape);
}

/* Largest Extreme Value (double exponential): mean == given mean. */
static double lev_sample(double mean, double sigma_floor)
{
    double sigma = mean * 0.02;
    if (sigma < sigma_floor)
        sigma = sigma_floor;
    double location = mean - EULER_MASCHERONI * sigma;
    return location - sigma * log(-log(rng_u()));
}

/* IP_TOS = tos; SO_PRIORITY = tos>>5 -> same TID/AC as the ns-3 helper. */
static void apply_tos(int fd, int tos)
{
    if (tos < 0)
        return;
    int t = tos & 0xff;
    setsockopt(fd, IPPROTO_IP, IP_TOS, &t, sizeof(t));
    int prio = (tos >> 5) & 0x7;
    setsockopt(fd, SOL_SOCKET, SO_PRIORITY, &prio, sizeof(prio));
}

#if defined(UDP_RATE)
int main(int argc, char **argv)
{
    const char *dst = NULL, *src = NULL, *mode = "cbr";
    int port = 0, n = 1, tos = -1, payload = 1448;
    double mbps = 1.0, secs = 10.0;
    double shape = 0.8099, lev_interval_ms = 15.0, lev_size = 240.0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-c") && i + 1 < argc) dst = argv[++i];
        else if (!strcmp(argv[i], "-p") && i + 1 < argc) port = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-b") && i + 1 < argc) mbps = atof(argv[++i]);
        else if (!strcmp(argv[i], "-t") && i + 1 < argc) secs = atof(argv[++i]);
        else if (!strcmp(argv[i], "-s") && i + 1 < argc) src = argv[++i];
        else if (!strcmp(argv[i], "-T") && i + 1 < argc) tos = (int)strtol(argv[++i], NULL, 0);
        else if (!strcmp(argv[i], "-M") && i + 1 < argc) mode = argv[++i];
        else if (!strcmp(argv[i], "-n") && i + 1 < argc) n = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-P") && i + 1 < argc) payload = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-K") && i + 1 < argc) shape = atof(argv[++i]);
        else if (!strcmp(argv[i], "-I") && i + 1 < argc) lev_interval_ms = atof(argv[++i]);
        else if (!strcmp(argv[i], "-Z") && i + 1 < argc) lev_size = atof(argv[++i]);
    }
    if (!dst || port <= 0 || mbps <= 0 || secs <= 0) {
        fprintf(stderr, "usage: udp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC] "
                        "[-T TOS] [-M cbr|weibull|lev] [mode opts]\n");
        return 2;
    }
    if (payload > DATAGRAM_MAX)
        payload = DATAGRAM_MAX;
    if (payload < 1)
        payload = 1;
    if (lev_size > DATAGRAM_MAX)
        lev_size = DATAGRAM_MAX;
    if (lev_size < 1)
        lev_size = 1;
    int weibull = !strcmp(mode, "weibull");
    int lev = !strcmp(mode, "lev");
    if (!weibull && !lev && strcmp(mode, "cbr")) {
        fprintf(stderr, "unknown -M %s\n", mode);
        return 2;
    }

    struct sockaddr_in sa, bind_sa;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_port = htons((uint16_t)port);
    if (parse_ip(dst, &sa.sin_addr) < 0)
        return 2;
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) { perror("socket"); return 1; }
    apply_tos(fd, tos);
    if (src) {
        memset(&bind_sa, 0, sizeof(bind_sa));
        bind_sa.sin_family = AF_INET;
        if (parse_ip(src, &bind_sa.sin_addr) < 0)
            return 2;
        if (bind(fd, (struct sockaddr *)&bind_sa, sizeof(bind_sa)) < 0) {
            perror("bind");
            return 1;
        }
    }
    rng_seed();
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    static char buf[DATAGRAM_MAX];
    memset(buf, 0x5a, sizeof(buf));

    unsigned long long frames = 0, pkts = 0, bytes = 0;
    double start = now_s(), end = start + secs, next = start;

    if (weibull) {
        /* TgaxVideoTraffic CUSTOM: scale = 6950 * rate/2Mbps, shape 0.8099,
         * interarrival = mean frame time at the class rate. */
        double scale = 6950.0 * (mbps / 2.0);
        double mean = scale * exp(lgamma(1.0 + 1.0 / shape));
        double interval = mean * 8.0 / (mbps * 1e6);
        while (!stop && now_s() < end) {
            double fs = weibull_sample(scale, shape);
            long remaining = fs < 1 ? 1 : (long)fs;
            frames++;
            while (remaining > 0) {
                int chunk = remaining > DATAGRAM_MAX ? DATAGRAM_MAX : (int)remaining;
                if (sendto(fd, buf, chunk, 0, (struct sockaddr *)&sa, sizeof(sa)) == chunk) {
                    pkts++;
                    bytes += chunk;
                }
                remaining -= chunk;
            }
            next += interval;
            sleep_until(next);
        }
    } else if (lev) {
        /* RtaTigMobileGaming CUSTOM, steady GAMING stage only. */
        while (!stop && now_s() < end) {
            double iv_us = lev_sample(lev_interval_ms * 1000.0, 1.0);
            double sz = lev_sample(lev_size, 1.0);
            int len = sz < 1 ? 1 : (int)(sz + 0.5);
            if (len > DATAGRAM_MAX)
                len = DATAGRAM_MAX;
            if (sendto(fd, buf, len, 0, (struct sockaddr *)&sa, sizeof(sa)) == len) {
                pkts++;
                bytes += len;
            }
            frames++;
            next += iv_us / 1e6;
            if (next < now_s())   /* catch up if we fell behind */
                next = now_s();
            sleep_until(next);
        }
    } else {
        if (n < 1)
            n = 1;
        double interval = (payload * (double)n * 8.0) / (mbps * 1e6);
        while (!stop && now_s() < end) {
            for (int k = 0; k < n; k++) {
                if (sendto(fd, buf, payload, 0, (struct sockaddr *)&sa, sizeof(sa)) == payload) {
                    pkts++;
                    bytes += payload;
                }
            }
            frames += n;
            next += interval;
            sleep_until(next);
        }
    }
    close(fd);
    printf("udp_rate stats: mode=%s port=%d frames=%llu pkts=%llu bytes=%llu "
           "elapsed=%.3f mbps=%.3f\n",
           mode, port, frames, pkts, bytes, now_s() - start,
           bytes * 8.0 / (now_s() - start) / 1e6);
    return 0;
}
#elif defined(TCP_RATE)
int main(int argc, char **argv)
{
    const char *dst = NULL, *src = NULL;
    int port = 0, tos = -1;
    double mbps = 1.0, secs = 10.0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-c") && i + 1 < argc) dst = argv[++i];
        else if (!strcmp(argv[i], "-p") && i + 1 < argc) port = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-b") && i + 1 < argc) mbps = atof(argv[++i]);
        else if (!strcmp(argv[i], "-t") && i + 1 < argc) secs = atof(argv[++i]);
        else if (!strcmp(argv[i], "-s") && i + 1 < argc) src = argv[++i];
        else if (!strcmp(argv[i], "-T") && i + 1 < argc) tos = (int)strtol(argv[++i], NULL, 0);
    }
    if (!dst || port <= 0 || mbps <= 0 || secs <= 0) {
        fprintf(stderr, "usage: tcp_rate -c IP -p PORT -b MBPS -t SEC [-s SRC] [-T TOS]\n");
        return 2;
    }
    struct sockaddr_in sa, bind_sa;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_port = htons((uint16_t)port);
    if (parse_ip(dst, &sa.sin_addr) < 0)
        return 2;
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) { perror("socket"); return 1; }
    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    apply_tos(fd, tos);
    if (src) {
        memset(&bind_sa, 0, sizeof(bind_sa));
        bind_sa.sin_family = AF_INET;
        if (parse_ip(src, &bind_sa.sin_addr) < 0)
            return 2;
        if (bind(fd, (struct sockaddr *)&bind_sa, sizeof(bind_sa)) < 0) {
            perror("bind");
            return 1;
        }
    }
    if (connect(fd, (struct sockaddr *)&sa, sizeof(sa)) < 0) {
        /* The peer's sink may come up a moment after this source (two-phase
         * start); retry briefly before giving up. */
        int ok = 0;
        for (int t = 0; t < 5; t++) {
            sleep_until(now_s() + 2.0);
            if (connect(fd, (struct sockaddr *)&sa, sizeof(sa)) == 0) {
                ok = 1;
                break;
            }
        }
        if (!ok) {
            perror("connect");
            return 1;
        }
    }
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    static char buf[1448];   /* sim bulk-send-size */
    memset(buf, 0x5a, sizeof(buf));
    double interval = (sizeof(buf) * 8.0) / (mbps * 1e6);
    double start = now_s(), end = start + secs, next = start;
    unsigned long long bytes = 0;
    while (!stop && now_s() < end) {
        ssize_t r = write(fd, buf, sizeof(buf));
        if (r <= 0)
            break;
        bytes += r;
        next += interval;
        sleep_until(next);
    }
    close(fd);
    printf("tcp_rate stats: port=%d bytes=%llu elapsed=%.3f mbps=%.3f\n",
           port, bytes, now_s() - start, bytes * 8.0 / (now_s() - start) / 1e6);
    return 0;
}
#elif defined(TCP_SINK)
int main(int argc, char **argv)
{
    int port = 0;
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "-l") && i + 1 < argc)
            port = atoi(argv[++i]);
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
    /* periodic stats so a kill -9 stop still leaves a readable total */
    double start = now_s(), next_report = start + 10.0;
    unsigned long long bytes = 0, conns = 0;
    static char buf[65536];
    while (!stop) {
        struct pollfd pfd = {fd, POLLIN, 0};
        int pr = poll(&pfd, 1, 1000);
        if (pr <= 0) {
            if (now_s() >= next_report) {
                next_report = now_s() + 10.0;
                printf("tcp_sink stats: port=%d conns=%llu bytes=%llu elapsed=%.1f\n",
                       port, conns, bytes, now_s() - start);
                fflush(stdout);
            }
            continue;
        }
        int c = accept(fd, NULL, NULL);
        if (c < 0) {
            if (errno == EINTR)
                continue;
            break;
        }
        conns++;
        while (!stop) {
            ssize_t r = read(c, buf, sizeof(buf));
            if (r <= 0)
                break;
            bytes += r;
        }
        close(c);
    }
    close(fd);
    printf("tcp_sink final: port=%d conns=%llu bytes=%llu elapsed=%.1f\n",
           port, conns, bytes, now_s() - start);
    return 0;
}
#elif defined(UDP_SINK)
/* Receives on one UDP port and, like a per-flow PacketSink, reports the
 * traffic it absorbed.  IP_RECVTOS lets the smoke test verify that each
 * class's DSCP/TOS (0x70 BE / 0xb8 VI / 0xc0 VO) arrives as marked. */
int main(int argc, char **argv)
{
    int port = 0;
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "-l") && i + 1 < argc)
            port = atoi(argv[++i]);
    if (port <= 0) { fprintf(stderr, "usage: udp_sink -l PORT\n"); return 2; }
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    setsockopt(fd, IPPROTO_IP, IP_RECVTOS, &one, sizeof(one));
    int rcvbuf = 4 * 1024 * 1024;
    setsockopt(fd, SOL_SOCKET, SO_RCVBUF, &rcvbuf, sizeof(rcvbuf));
    struct sockaddr_in sa;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_addr.s_addr = htonl(INADDR_ANY);
    sa.sin_port = htons((uint16_t)port);
    if (bind(fd, (struct sockaddr *)&sa, sizeof(sa)) < 0) { perror("bind"); return 1; }
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    double start = now_s(), next_report = start + 10.0;
    unsigned long long bytes = 0, pkts = 0;
    unsigned long long tos_hist[256];
    memset(tos_hist, 0, sizeof(tos_hist));
    static char buf[65536];
    struct timeval tv = {1, 0};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    char cmsgbuf[256];
    while (!stop) {
        struct pollfd pfd = {fd, POLLIN, 0};
        int pr = poll(&pfd, 1, 1000);
        if (pr <= 0) {
            if (now_s() >= next_report) {
                next_report = now_s() + 10.0;
                printf("udp_sink stats: port=%d pkts=%llu bytes=%llu elapsed=%.1f\n",
                       port, pkts, bytes, now_s() - start);
                fflush(stdout);
            }
            continue;
        }
        struct iovec iov = { buf, sizeof(buf) };
        struct msghdr mh;
        memset(&mh, 0, sizeof(mh));
        mh.msg_iov = &iov;
        mh.msg_iovlen = 1;
        mh.msg_control = cmsgbuf;
        mh.msg_controllen = sizeof(cmsgbuf);
        ssize_t r = recvmsg(fd, &mh, MSG_DONTWAIT);
        if (r < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)
                continue;
            break;
        }
        int tos = -1;
        for (struct cmsghdr *cm = CMSG_FIRSTHDR(&mh); cm; cm = CMSG_NXTHDR(&mh, cm)) {
            if (cm->cmsg_level == IPPROTO_IP && cm->cmsg_type == IP_TOS) {
                tos = *(unsigned char *)CMSG_DATA(cm);
                break;
            }
        }
        pkts++;
        bytes += r;
        if (tos >= 0)
            tos_hist[tos & 0xff]++;
    }
    close(fd);
    printf("udp_sink final: port=%d pkts=%llu bytes=%llu elapsed=%.1f",
           port, pkts, bytes, now_s() - start);
    for (int t = 0; t < 256; t++)
        if (tos_hist[t])
            printf(" tos[0x%02x]=%llu", t, tos_hist[t]);
    printf("\n");
    return 0;
}
#else
#error "define UDP_RATE, TCP_RATE, TCP_SINK or UDP_SINK"
#endif
