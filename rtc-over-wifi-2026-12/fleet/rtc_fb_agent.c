// rtc_fb_agent.c - read mac80211:wifi_dscp trace_pipe and forward RTC feedback
// events to the local endpoint over UDP.
//
// Build (OpenWrt SDK):
//   aarch64-openwrt-linux-musl-gcc -O2 -static -o rtc_fb_agent rtc_fb_agent.c
//
// Usage:
//   rtc_fb_agent [--dest ip:port] [--dest2 ip:port]
//                [--role ow3|ow1_5g|ow2_ap] [--iface name]
//                [--filter1 all|video|q|ans|ctrl]
//                [--filter2 all|video|q|ans|ctrl] [--verbose]

#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/select.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#define TRACE_PIPE "/sys/kernel/debug/tracing/trace_pipe"
#define MAGIC 0x52544346u /* 'RTCF' */
#define VER 1

/* `reserved` in the wire event: which device/role produced the event.
 * 0 is kept for older agents that did not set it. */
#define ROLE_UNKNOWN 0
#define ROLE_OW3 1
#define ROLE_OW1_5G 2
#define ROLE_OW2_AP 3

/* Which tag class to forward. 0 = all. */
#define FILTER_ALL 0
#define FILTER_VIDEO 1
#define FILTER_Q 2
#define FILTER_ANS 3
#define FILTER_CTRL 4

static int parse_role(const char *s)
{
    if (!strcmp(s, "ow3"))
        return ROLE_OW3;
    if (!strcmp(s, "ow1_5g") || !strcmp(s, "ow1"))
        return ROLE_OW1_5G;
    if (!strcmp(s, "ow2_ap") || !strcmp(s, "ow2"))
        return ROLE_OW2_AP;
    return ROLE_UNKNOWN;
}

static int parse_filter(const char *s)
{
    if (!strcmp(s, "video"))
        return FILTER_VIDEO;
    if (!strcmp(s, "q"))
        return FILTER_Q;
    if (!strcmp(s, "ans"))
        return FILTER_ANS;
    if (!strcmp(s, "ctrl"))
        return FILTER_CTRL;
    return FILTER_ALL;
}

static int tag_class_ok(unsigned int tag, int filter)
{
    unsigned int c = tag & 0xC0000000u;

    switch (filter) {
    case FILTER_VIDEO:
        return c == 0;
    case FILTER_Q:
        return c == 0x40000000u;
    case FILTER_ANS:
        return c == 0x80000000u;
    case FILTER_CTRL:
        return c == 0xC0000000u;
    default:
        return 1;
    }
}

struct __attribute__((packed)) rtc_fb_evt {
    uint32_t magic;
    uint16_t ver;
    uint16_t len;
    uint64_t t_mono_ns;
    uint64_t t_real_ns;
    uint32_t tag;
    uint32_t ifindex;
    uint16_t frame_len;
    uint8_t dir;
    uint8_t stage;
    uint8_t acked;
    uint8_t dropped;
    uint8_t retry;
    uint8_t tid;
    uint16_t rate;
    uint16_t reserved;
    uint32_t seq;       /* v2: per-agent monotonic event sequence */
    uint32_t agent_id;  /* v2: role<<16 | ifindex, or --id */
};

#define HB_MAGIC 0x48435452u /* 'RTCH' */
struct __attribute__((packed)) rtc_fb_hb {
    uint32_t magic;
    uint16_t ver;
    uint16_t len;
    uint32_t agent_id;
    uint32_t seq;
    uint32_t enq;
    uint32_t deq;
    uint32_t ack_ok;
    uint32_t ack_fail;
    uint32_t dropped;
    uint32_t orphan;
    uint64_t t_mono;
};

#define HSZ 1024
struct hent {
    unsigned long long skb;
    unsigned int tag;
    unsigned long long t;
};
static struct hent ht[HSZ];

static volatile sig_atomic_t stop;

static uint32_t g_seq;
static uint32_t g_agent_id;
static uint32_t g_enq, g_deq, g_ack_ok, g_ack_fail, g_dropped, g_orphan;

static void on_signal(int sig)
{
    (void)sig;
    stop = 1;
}

static unsigned long long now_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (unsigned long long)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static void send_hb(int sock, struct sockaddr_in *sa, struct sockaddr_in *sa2,
                    int has2)
{
    struct rtc_fb_hb hb;

    memset(&hb, 0, sizeof(hb));
    hb.magic = HB_MAGIC;
    hb.ver = 2;
    hb.len = sizeof(hb);
    hb.agent_id = g_agent_id;
    hb.seq = g_seq;
    hb.enq = g_enq;
    hb.deq = g_deq;
    hb.ack_ok = g_ack_ok;
    hb.ack_fail = g_ack_fail;
    hb.dropped = g_dropped;
    hb.orphan = g_orphan;
    hb.t_mono = now_ns();
    sendto(sock, &hb, sizeof(hb), 0, (struct sockaddr *)sa, sizeof(*sa));
    if (has2)
        sendto(sock, &hb, sizeof(hb), 0, (struct sockaddr *)sa2, sizeof(*sa2));
}

static int g_hb_ms;
static int g_hb_sock;
static int g_hb_has2;
static struct sockaddr_in g_hb_sa, g_hb_sa2;

static void *hb_thread(void *arg)
{
    (void)arg;
    while (!stop) {
        struct timespec ts;
        ts.tv_sec = g_hb_ms / 1000;
        ts.tv_nsec = (long)(g_hb_ms % 1000) * 1000000L;
        nanosleep(&ts, NULL);
        if (stop)
            break;
        send_hb(g_hb_sock, &g_hb_sa, &g_hb_sa2, g_hb_has2);
    }
    return NULL;
}

static unsigned hash64(unsigned long long x)
{
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdULL;
    x ^= x >> 33;
    return (unsigned)(x & (HSZ - 1));
}

static void ht_put(unsigned long long skb, unsigned int tag)
{
    unsigned i = hash64(skb);
    ht[i].skb = skb;
    ht[i].tag = tag;
    ht[i].t = now_ns();
}

static int ht_get(unsigned long long skb, unsigned int *tag)
{
    unsigned i = hash64(skb);
    if (ht[i].skb == skb) {
        *tag = ht[i].tag;
        ht[i].skb = 0;
        return 0;
    }
    return -1;
}

static int field_u64(const char *line, const char *key, int base,
                     unsigned long long *out)
{
    const char *p = strstr(line, key);
    char *end;

    if (!p)
        return -1;
    p += strlen(key);
    *out = strtoull(p, &end, base);
    return end == p ? -1 : 0;
}

static const char *stage_name(unsigned stage)
{
    switch (stage) {
    case 0: return "ENQ";
    case 1: return "DEQ";
    case 2: return "ACK";
    case 3: return "RX";
    default: return "?";
    }
}

int main(int argc, char **argv)
{
    const char *dest = "192.168.240.10:9999";
    const char *dest2 = NULL;
    const char *iface = NULL;
    int verbose = 0;
    int filter1 = FILTER_ALL, filter2 = FILTER_ALL;
    int role = ROLE_UNKNOWN;
    unsigned int ifindex = 0;
    unsigned int agent_id_arg = 0;
    /* Simulation-equivalent default: plain v1 44-byte events on a wired,
     * lossless event path -- no seq/agent_id trailer, no heartbeat.  Enable
     * the v2 extras explicitly with --v2 / --heartbeat-ms N when needed. */
    int heartbeat_ms = 0;
    int emit_v2 = 0;
    int sock;
    int has2 = 0;
    FILE *fp;
    char line[1024];
    char ip[64];
    int port;
    struct sockaddr_in sa, sa2;

    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--dest") && i + 1 < argc) {
            dest = argv[++i];
        } else if (!strcmp(argv[i], "--dest2") && i + 1 < argc) {
            dest2 = argv[++i];
        } else if (!strcmp(argv[i], "--filter1") && i + 1 < argc) {
            filter1 = parse_filter(argv[++i]);
        } else if (!strcmp(argv[i], "--filter2") && i + 1 < argc) {
            filter2 = parse_filter(argv[++i]);
        } else if (!strcmp(argv[i], "--role") && i + 1 < argc) {
            role = parse_role(argv[++i]);
        } else if (!strcmp(argv[i], "--iface") && i + 1 < argc) {
            iface = argv[++i];
        } else if (!strcmp(argv[i], "--heartbeat-ms") && i + 1 < argc) {
            heartbeat_ms = atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--v2")) {
            emit_v2 = 1;
        } else if (!strcmp(argv[i], "--id") && i + 1 < argc) {
            agent_id_arg = (unsigned int)strtoul(argv[++i], NULL, 0);
        } else if (!strcmp(argv[i], "--verbose")) {
            verbose = 1;
        } else {
            fprintf(stderr,
                    "usage: %s [--dest ip:port] [--dest2 ip:port] "
                    "[--role ow3|ow1_5g|ow2_ap] [--iface ifname] "
                    "[--filter1 all|video|q|ans|ctrl] "
                    "[--filter2 all|video|q|ans|ctrl] "
                    "[--heartbeat-ms N] [--id N] [--v2] [--verbose]\n", argv[0]);
            return 2;
        }
    }

    if (sscanf(dest, "%63[^:]:%d", ip, &port) != 2) {
        fprintf(stderr, "bad --dest %s\n", dest);
        return 2;
    }

    sock = socket(AF_INET, SOCK_DGRAM, 0);
    if (sock < 0) {
        perror("socket");
        return 1;
    }
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_port = htons((uint16_t)port);
    if (inet_pton(AF_INET, ip, &sa.sin_addr) != 1) {
        fprintf(stderr, "bad ip %s\n", ip);
        return 2;
    }

    if (dest2) {
        if (sscanf(dest2, "%63[^:]:%d", ip, &port) != 2) {
            fprintf(stderr, "bad --dest2 %s\n", dest2);
            return 2;
        }
        memset(&sa2, 0, sizeof(sa2));
        sa2.sin_family = AF_INET;
        sa2.sin_port = htons((uint16_t)port);
        if (inet_pton(AF_INET, ip, &sa2.sin_addr) != 1) {
            fprintf(stderr, "bad ip2 %s\n", ip);
            return 2;
        }
        has2 = 1;
    }

    if (iface) {
        ifindex = if_nametoindex(iface);
        if (!ifindex)
            fprintf(stderr, "warning: cannot resolve iface %s: %s\n",
                    iface, strerror(errno));
    }

    g_agent_id = agent_id_arg ? agent_id_arg
                              : (((uint32_t)role << 16) | (ifindex & 0xffffu));

    fp = fopen(TRACE_PIPE, "r");
    if (!fp) {
        perror(TRACE_PIPE);
        return 1;
    }
    setvbuf(fp, NULL, _IOLBF, 0);
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    fprintf(stderr, "rtc_fb_agent: %s -> %s%s%s\n", TRACE_PIPE, dest,
            dest2 ? " + " : "", dest2 ? dest2 : "");

    if (heartbeat_ms > 0) {
        g_hb_ms = heartbeat_ms;
        g_hb_sock = sock;
        g_hb_has2 = has2;
        g_hb_sa = sa;
        g_hb_sa2 = sa2;
        pthread_t hbt;
        if (pthread_create(&hbt, NULL, hb_thread, NULL) == 0)
            pthread_detach(hbt);
    }

    while (!stop && fgets(line, sizeof(line), fp)) {
        unsigned long long dir, stage, dscp, len, skb, ts, acked, retry;
        unsigned long long tag, dropped, ts_real;
        unsigned long long tid = 0, rate = 0;
        struct rtc_fb_evt ev;


        if (!strstr(line, "wifi_dscp:"))
            continue;
        if (field_u64(line, "dir=", 0, &dir) ||
            field_u64(line, "stage=", 0, &stage) ||
            field_u64(line, "dscp=", 0, &dscp) ||
            field_u64(line, "len=", 0, &len) ||
            field_u64(line, "skb=", 16, &skb) ||
            field_u64(line, "ts=", 0, &ts) ||
            field_u64(line, "acked=", 0, &acked) ||
            field_u64(line, "retry=", 0, &retry) ||
            field_u64(line, "tag=", 0, &tag) ||
            field_u64(line, "dropped=", 0, &dropped) ||
            field_u64(line, "ts_real=", 0, &ts_real))
            continue;

        /* Optional fields; older tracepoint formats leave them at 0. */
        field_u64(line, "tid=", 0, &tid);
        field_u64(line, "rate=", 0, &rate);

        if (!dir && stage == 0) {
            ht_put(skb, (unsigned)tag);
        } else if (!dir && stage == 2) {
            unsigned int t;
            if (!ht_get(skb, &t)) {
                tag = t;
            } else {
                /* ACK for a frame we never saw at ENQ (SSH/IP traffic).
                 * Forwarding it with tag=0 would poison the state machine. */
                ++g_orphan;
                if (verbose)
                    fprintf(stderr, "ACK orphan skb=%llx\n", skb);
                continue;
            }
        }

        memset(&ev, 0, sizeof(ev));
        uint16_t ev_len = emit_v2 ? (uint16_t)sizeof(ev)
                                  : (uint16_t)44;  /* v1: no seq/agent_id */
        ev.magic = MAGIC;
        ev.ver = 2;
        ev.len = ev_len;
        ev.t_mono_ns = ts;
        ev.t_real_ns = ts_real;
        ev.tag = (uint32_t)tag;
        ev.ifindex = ifindex;
        ev.frame_len = (uint16_t)len;
        ev.dir = (uint8_t)dir;
        ev.stage = (uint8_t)stage;
        /* ns-3 semantics: a MAC tx that fails after the retry limit is a
         * DroppedMpdu(retry-limit).  Normalize failed ACKs to dropped=1 so
         * the gateway sees the same three drop reasons as the simulation. */
        if (stage == 2 && !acked)
            dropped = 1;
        ev.acked = (uint8_t)acked;
        ev.dropped = (uint8_t)dropped;
        ev.retry = (uint8_t)retry;
        ev.tid = (uint8_t)tid;
        ev.rate = (uint16_t)rate;
        ev.reserved = (uint16_t)role;
        ev.seq = ++g_seq;
        ev.agent_id = g_agent_id;

        if (stage == 0) {
            ++g_enq;
        } else if (stage == 1) {
            ++g_deq;
        } else if (stage == 2) {
            if (acked)
                ++g_ack_ok;
            else
                ++g_ack_fail;
            if (dropped)
                ++g_dropped;
        }

        if (verbose)
            fprintf(stderr,
                    "%s tag=%u dir=%llu len=%llu acked=%llu retry=%llu dropped=%llu\n",
                    stage_name((unsigned)stage), ev.tag, dir, len, acked,
                    retry, dropped);

        {
            int send1, send2 = has2;
            uint32_t t32 = (uint32_t)tag;

            send1 = tag_class_ok(t32, filter1);
            if (filter1 != FILTER_ALL)
                send1 = send1 && (dir == 0);

            if (has2 && filter2 != FILTER_ALL) {
                send2 = tag_class_ok(t32, filter2);
                send2 = send2 && (dir == 1);
            }

            if (send1 && sendto(sock, &ev, ev_len, 0,
                                (struct sockaddr *)&sa, sizeof(sa)) < 0 &&
                verbose)
                perror("sendto");
            if (send2 && sendto(sock, &ev, ev_len, 0,
                                (struct sockaddr *)&sa2, sizeof(sa2)) < 0 &&
                verbose)
                perror("sendto2");
        }
    }

    fclose(fp);
    close(sock);
    return 0;
}
