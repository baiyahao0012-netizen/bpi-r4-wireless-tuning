// vflood: synthetic RTC video (0x88B5) sender for deadline/FEC-off baselines.
// usage: vflood <iface> <src_mac> <dst_mac> <fps> <seconds> [frags] [payload]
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

static int mac_parse(const char *s, uint8_t o[6]) {
    unsigned v[6];
    if (sscanf(s, "%x:%x:%x:%x:%x:%x", &v[0],&v[1],&v[2],&v[3],&v[4],&v[5]) != 6) return -1;
    for (int i=0;i<6;i++) o[i]=(uint8_t)v[i];
    return 0;
}
static void b16(uint8_t *p, uint16_t v){p[0]=v>>8;p[1]=v;}
static void b32(uint8_t *p, uint32_t v){p[0]=v>>24;p[1]=v>>16;p[2]=v>>8;p[3]=v;}
static void b64(uint8_t *p, uint64_t v){for(int i=0;i<8;i++)p[i]=v>>(56-8*i);}
static uint64_t now_ns(void){struct timespec t;clock_gettime(CLOCK_REALTIME,&t);return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;}

int main(int argc, char **argv) {
    if (argc < 6) { fprintf(stderr, "usage: %s iface src dst fps seconds [frags] [payload]\n", argv[0]); return 2; }
    const char *ifn=argv[1]; uint8_t src[6],dst[6];
    if (mac_parse(argv[2],src)||mac_parse(argv[3],dst)) { fprintf(stderr,"bad mac\n"); return 1; }
    int fps=atoi(argv[4]), secs=atoi(argv[5]);
    int frags=(argc>6)?atoi(argv[6]):28, pl=(argc>7)?atoi(argv[7]):1400;
    int fd=socket(AF_PACKET,SOCK_RAW,htons(ETH_P_ALL));
    if (fd<0){perror("socket");return 1;}
    struct sockaddr_ll sll; memset(&sll,0,sizeof sll);
    sll.sll_family=AF_PACKET; sll.sll_ifindex=if_nametoindex(ifn); sll.sll_halen=6;
    memcpy(sll.sll_addr,dst,6);
    if(!sll.sll_ifindex){fprintf(stderr,"no iface\n");return 1;}
    uint8_t *buf=malloc(14+18+18+pl);
    int total=fps*secs, sent=0;
    for(int f=0; f<total; f++){
        uint64_t ts=now_ns();
        for(int fi=0; fi<frags; fi++){
            memset(buf,0,14+18+18+pl);
            memcpy(buf,dst,6); memcpy(buf+6,src,6); b16(buf+12,0x88B5);
            uint8_t *rt=buf+14;
            memcpy(rt,"RTCP",4); rt[4]=1; rt[5]=1;                 /* T_VIDEO */
            b32(rt+6,((uint32_t)(f&0xFFFF)<<16)|(uint32_t)(fi&0xFFFF)); /* tag */
            b64(rt+10,ts);
            uint8_t *vh=rt+18;                                     /* VI: idx,pts,fi,ft,plen */
            b32(vh+0,f); b64(vh+4,(uint64_t)f*1000000/fps); b16(vh+12,fi);
            b16(vh+14,frags); b16(vh+16,pl);
            uint8_t *pay=vh+18;
            for(int i=0;i<pl;i++) pay[i]=(uint8_t)(i+f+fi);
            if(sendto(fd,buf,14+18+18+pl,0,(struct sockaddr*)&sll,sizeof sll)<0) perror("sendto");
            sent++;
        }
        struct timespec nxt={0,0}; nxt.tv_nsec=(long)(1e9/fps); nanosleep(&nxt,0);
    }
    printf("vflood sent %d frames / %d frags\n", total, sent);
    return 0;
}
