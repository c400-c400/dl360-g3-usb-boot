/* SPDX-License-Identifier: MIT */
/* P31 03/03/2005, F000:14E0. Only the matching integrated OHCI. */
.intel_syntax noprefix
.code16
.section .text
.global enable_nocp
.equ SELECTOR, 0x80007a00
.equ BAR, 0xf5e70000

enable_nocp:
    pushf
    cli
    pushad
    push ds
    push es
    mov dx, 0xcf8
    in eax, dx
    mov esi, eax
    mov eax, SELECTOR
    call read_config
    cmp eax, 0x02201166
    jne done
    mov eax, SELECTOR + 8
    call read_config
    cmp eax, 0x0c031005
    jne done
    mov eax, SELECTOR + 4
    call read_config
    test al, 2
    jz done
    mov eax, SELECTOR + 0x10
    call read_config
    cmp eax, BAR
    jne done
    mov bp, offset mmio
    jmp 0x1600

mmio:
    mov edi, BAR
    cmp byte ptr [edi], 0x10
    jne leave_flat
    mov eax, [edi+0x48]
    mov ecx, eax
    and ecx, 0xffffe7ff
    cmp ecx, 0x01000204
    jne leave_flat
    test ax, 0x1000
    jnz leave_flat
    or ax, 0x1000
    mov [edi+0x48], eax

leave_flat:
    mov bp, offset done
    jmp 0x162f

done:
    mov dx, 0xcf8
    mov eax, esi
    out dx, eax
    pop es
    pop ds
    popad
    popf
    jmp NEXT_ENTRY

read_config:
    mov dx, 0xcf8
    out dx, eax
    mov dx, 0xcfc
    in eax, dx
    ret
