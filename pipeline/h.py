import sys
for f in sys.argv[1:]:
    s=open(f,encoding='utf-8').read().rstrip('\n'); x=0
    for c in s: x=(x*31+ord(c))&0xffffffff
    print(f,len(s),x)
