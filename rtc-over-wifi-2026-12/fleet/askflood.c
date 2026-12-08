// askflood: send RTC-over-MAC question frames (0x88B6) for OW2 drop testing.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <stdint.h>
#include <time.h>
#include <arpa/inet.h>
#include <sys/socket.h>
#include <linux/if_packet.h>
#include <linux/if_ether.h>
#include <net/if.h>

static int mac_parse(const char *s, uint8_t out[6]) {
    unsigned v[6];
    if (sscanf(s, "%x:%x:%x:%x:%x:%x",
               &v[0], &v[1], &v[2], &v[3], &v[4], &v[5]) != 6)
        return -1;
    for (int i = 0; i < 6; i++) out[i] = (uint8_t)v[i];
    return 0;
}
static void put_be16(uint8_t *p, uint16_t v) { p[0] = v >> 8; p[1] = v; }
static void put_be32(uint8_t *p, uint32_t v) { p[0]=v>>24; p[1]=v>>16; p[2]=v>>8; p[3]=v; }
static void put_be64(uint8_t *p, uint64_t v) { for (int i=0;i<8;i++) p[i]=v>>(56-8*i); }

int main(int argc, char **argv) {
    const char *ifname = (argc > 1) ? argv[1] : "br-lan";
    const char *srcs   = (argc > 2) ? argv[2] : "36:19:86:e0:1e:ff";
    const char *dsts   = (argc > 3) ? argv[3] : "4c:bb:47:4c:5f:34";
    int count          = (argc > 4) ? atoi(argv[4]) : 30;
    int interval_ms    = (argc > 5) ? atoi(argv[5]) : 300;
    uint32_t base_qid  = (argc > 6) ? (uint32_t)strtoul(argv[6], 0, 0) : 90000;
    const char *text   = (argc > 7) ? argv[7] : "test";

    uint8_t src[6], dst[6];
    if (mac_parse(srcs, src) || mac_parse(dsts, dst)) {
        fprintf(stderr, "bad mac\n"); return 1;
    }
    int fd = socket(AF_PACKET, SOCK_RAW, htons(ETH_P_ALL));
    if (fd < 0) { perror("socket"); return 1; }
    struct sockaddr_ll sll;
    memset(&sll, 0, sizeof sll);
    sll.sll_family = AF_PACKET;
    sll.sll_ifindex = if_nametoindex(ifname);
    sll.sll_halen = 6;
    memcpy(sll.sll_addr, dst, 6);
    if (!sll.sll_ifindex) { fprintf(stderr, "no iface %s\n", ifname); return 1; }

    size_t tlen = strlen(text);
    uint8_t buf[14 + 18 + 30 + 64];
    for (int n = 0; n < count; n++) {
        uint32_t qid = base_qid + n;
        struct timespec ts;
        clock_gettime(CLOCK_MONOTONIC, &ts);
        uint64_t t0 = (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
        memset(buf, 0, sizeof buf);
        memcpy(buf, dst, 6); memcpy(buf + 6, src, 6);
        put_be16(buf + 12, 0x88B6);
        uint8_t *rt = buf + 14;
        memcpy(rt, "RTCP", 4); rt[4] = 1; rt[5] = 2;          /* T_QUESTION */
        put_be32(rt + 6, 0x40000000u | (qid & 0x3FFFFFFFu));  /* tag */
        put_be64(rt + 10, t0);
        uint8_t *qh = rt + 18;                                 /* QH !IIIQQH */
        put_be32(qh + 0, qid);        /* qid */
        put_be32(qh + 4, qid);        /* stream_id */
        put_be32(qh + 8, 0);          /* frame_idx */
        put_be64(qh + 12, 0);         /* pts_us */
        put_be64(qh + 20, t0);        /* t0_ns */
        put_be16(qh + 28, (uint16_t)tlen);
        memcpy(qh + 30, text, tlen);
        if (sendto(fd, buf, 14 + 18 + 30 + tlen, 0,
                   (struct sockaddr *)&sll, sizeof sll) < 0) perror("sendto");
        usleep(interval_ms * 1000);
    }
    printf("sent %d questions qid=%u..%u\n", count, base_qid,
           base_qid + (uint32_t)count - 1);
    return 0;
}
