/* SPDX-License-Identifier: MIT */
/* P31 03/03/2005, F000:13C0. IPL records are 16 bytes, at most eight. */
.intel_syntax noprefix
.code16
.section .text
.global register_usb
.equ ROM_SOURCE, 0xfffe3000
.equ STAGING, 0x30000
.equ TAG, 0x31334255
.equ A20_ENABLE, 0xa43f
.equ A20_DISABLE, 0xa50e

register_usb:
    call 0x6b8b
    /* The allocation helper can return without setting carry on a full table. */
    cmp byte ptr cs:[0x66b4], 8
    jae full
    call 0x6cf2
    or bx, 0x100
    mov word ptr es:[di], 4
    mov word ptr es:[di+2], bx
    mov dword ptr es:[di+4], 0
    mov word ptr es:[di+8], offset label
    mov word ptr es:[di+10], cs
    mov dword ptr es:[di+12], 0
    inc byte ptr es:[0x66b4]
full:
    ret

.org 0x40
dispatch:
    cmp ax, 4
    je usb
    cmp ax, 0x80
    je 0x6a88
    jmp 0x6aa0

usb:
    pushf
    cli
    pushad
    push ds
    push es
    xor bx, bx
    mov bp, offset check_a20
    jmp 0x1600

check_a20:
    mov bp, offset restore
    cmp word ptr ds:0x413, 384
    jb leave_flat
    /* Only write in our staging area. With A20 masked, the address
       one MiB above it aliases the same word. Restore it before retrying. */
    mov edi, STAGING
    mov edx, [edi]
    mov eax, [edi+0x100000]
    not eax
    mov [edi], eax
    cmp [edi+0x100000], eax
    mov [edi], edx
    jne copy_flat
    mov bp, offset enable_a20
    jmp 0x162f

enable_a20:
    call A20_ENABLE
    inc bx
    mov bp, offset copy_flat
    jmp 0x1600

copy_flat:
    mov bp, offset restore
    mov esi, ROM_SOURCE
    cmp dword ptr [esi], TAG
    jne leave_flat
    cmp word ptr [esi+4], PAYLOAD_SIZE
    jne leave_flat
    mov edi, STAGING
    mov ecx, PAYLOAD_SIZE / 4
    cld
    addr32 rep movsd
    mov esi, STAGING
    mov cx, PAYLOAD_SIZE / 2
    xor dx, dx
sum:
    addr32 lodsw
    add dx, ax
    loop sum
    test dx, dx
    jnz leave_flat
    mov bp, offset boot

leave_flat:
    jmp 0x162f

boot:
    sti
    lcall 0x3001, 0
restore:
    test bx, bx
    jz restore_registers
    call A20_DISABLE
restore_registers:
    pop es
    pop ds
    popad
    popf
    jmp 0x6aa0

label:
    .asciz "USB Storage"
