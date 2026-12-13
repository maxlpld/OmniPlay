"""Rebuild Beacon.gba using keystone-engine 0.9.2. No BIOS or vendor logo."""

from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
from pathlib import Path

src = """
mov r0,#0x4000000
mov r1,#0x400
add r1,r1,#3
strh r1,[r0]
mov r2,#110
mov r3,#78
mov r4,#32
mov r5,#40
mov r6,#0
mov r7,#0x6000000
mov r8,#0x9600
mov r9,#0x2000
clear:
strh r9,[r7],#2
subs r8,r8,#1
bne clear
frame:
ldrh r1,[r0,#6]
cmp r1,#160
bhs frame
wait:
ldrh r1,[r0,#6]
cmp r1,#160
blo wait
mov r7,r2
mov r8,r3
mov r9,#0x2000
bl square
mov r7,r4
mov r8,r5
bl square
add r1,r0,#0x100
ldrh r1,[r1,#0x30]
tst r1,#16
addeq r2,r2,#2
tst r1,#32
subeq r2,r2,#2
tst r1,#64
subeq r3,r3,#2
tst r1,#128
addeq r3,r3,#2
cmp r2,#0
movlt r2,#0
cmp r2,#232
movgt r2,#232
cmp r3,#14
movlt r3,#14
cmp r3,#152
movgt r3,#152
sub r1,r2,r4
add r1,r1,#7
cmp r1,#14
bhi draw
sub r1,r3,r5
add r1,r1,#7
cmp r1,#14
bhi draw
mov r7,r6
mov r8,#2
mov r9,#0x7c00
add r9,r9,#0x3e0
bl square
add r6,r6,#10
cmp r6,#240
moveq r6,#0
add r4,r4,#83
cmp r4,#232
subge r4,r4,#232
add r5,r5,#53
cmp r5,#152
subge r5,r5,#136
draw:
mov r7,r4
mov r8,r5
mov r9,#0x300
add r9,r9,#0x1f
bl square
mov r7,r2
mov r8,r3
mov r9,#0x8000
sub r9,r9,#1
bl square
b frame
square:
mov r10,#240
mla r11,r8,r10,r7
mov r10,#0x6000000
add r10,r10,r11,lsl #1
mov r11,#8
row:
mov r12,#8
column:
strh r9,[r10],#2
subs r12,r12,#1
bne column
add r10,r10,#464
subs r11,r11,#1
bne row
bx lr
"""
code = bytes(Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src)[0])
b = bytearray(32768)
b[:4] = bytes.fromhex("2e0000ea")
b[160:178] = b"BEACON      BECN01"
b[178] = 150
b[189] = (-sum(b[160:189]) - 25) & 255
b[192 : 192 + len(code)] = code
Path(__file__).with_name("Beacon.gba").write_bytes(b)
