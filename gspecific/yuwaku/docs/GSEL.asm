; PC-98 DOS menu helper. NASM: nasm -f bin GSEL.asm -o GSEL.COM
; DOS keyboard input (no IBM BIOS dependency); return ERRORLEVEL 1 or 2.
bits 16
org 100h
read_key:
    mov ah, 08h
    int 21h
    cmp al, '1'
    jb read_key
    cmp al, '2'
    ja read_key
    sub al, '0'
    mov ah, 4Ch
    int 21h
