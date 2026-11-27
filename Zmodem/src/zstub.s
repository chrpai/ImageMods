; ---------------------------------------------------------------------------
; ++ ZMODEM  -  the loader stub
;
; This is the file Image loads as "++ zmodem". On its first call it picks
; the real module for the RS232 driver that is running and loads it over
; itself at $C000, then jumps back to $C000 with the original X and Y, so
; the call goes on as if the real module had been loaded in the first place:
;
;   ++ ZMODEM.NET   the Ultimate Net driver is installed ($0812 = "UN")
;   ++ ZMODEM.SW    any other driver (SwiftLink, user port)
;
; Image only loads a "++" module again when a different one was used in
; between, and it loads this stub again after every boot, so a board can be
; switched between SwiftLink and Ultimate Net without touching the files.
;
; The load copies what Image's own routine does (the & function 7 in
; ml 3.0, which loads ++ modules): SETMSG 0, SETLFS 1,device,0 with the
; device number at $07F7, SETNAM, the driver's disable ($0806) before the
; LOAD and enable ($0803) after it. The drive prefix is dr$, which line 28
; of im has just set (dr=5 gosub 3); the stub finds it in BASIC's simple
; variable table. Image's a$ can't be used, since line 5 reuses it.
;
; The LOAD overwrites this code, so the last part runs from $0200 (BASIC's
; input buffer, free here) and the file name is built there too.
; ---------------------------------------------------------------------------
SETMSG  = $ff90
SETLFS  = $ffba
SETNAM  = $ffbd
LOAD    = $ffd5
RSOFF   = $0806         ; driver disable / enable, as ml 3.0 calls them
RSON    = $0803
DEVNO   = $07f7         ; device number ml 3.0 keeps for its load
UNID    = $0812         ; the Ultimate Net driver has "UN" here
VARTAB  = $2d           ; start / end of BASIC's simple variables
ARYTAB  = $2f
ptr     = $b0           ; zero page scratch, as the module uses
ptr2    = $b2

TRAMP   = $0200         ; the part that runs while this code is overwritten
NAME    = $0238         ; the file name: up to 4 characters of dr$ + 13
NLEN    = $024a
SAVX    = $024b
SAVY    = $024c

        .import __TRAMP_LOAD__, __TRAMP_RUN__, __TRAMP_SIZE__

        .segment "CODE"
start:  stx SAVX
        sty SAVY
        ldx #<(__TRAMP_SIZE__-1)  ; the loader goes to $0200
cp:     lda __TRAMP_LOAD__,x
        sta __TRAMP_RUN__,x
        dex
        bpl cp

; dr$ is the variable "DR" with the string bit set; its text is the prefix
; of the file name, such as "5:". NLEN counts the name as it is built.
        lda #0
        sta NLEN
        lda VARTAB
        sta ptr
        lda VARTAB+1
        sta ptr+1
scan:   lda ptr+1
        cmp ARYTAB+1
        bcc chk
        bne pick                ; past the last variable: no prefix
        lda ptr
        cmp ARYTAB
        bcs pick
chk:    ldy #0
        lda (ptr),y
        cmp #$44                ; "D"
        bne nxt
        iny
        lda (ptr),y
        cmp #$d2                ; "R" with bit 7 set: a string variable
        beq gotdr
nxt:    clc
        lda ptr
        adc #7                  ; 7 bytes a variable
        sta ptr
        bcc scan
        inc ptr+1
        bne scan
gotdr:  ldy #2                  ; the string's length, then its address
        lda (ptr),y
        cmp #5
        bcc lenok
        lda #4                  ; longer than a drive number: cut it
lenok:  sta NLEN
        ldy #3
        lda (ptr),y
        sta ptr2
        iny
        lda (ptr),y
        sta ptr2+1
        ldy #0
        cpy NLEN
        beq pick
pre:    lda (ptr2),y
        sta NAME,y
        iny
        cpy NLEN
        bne pre

pick:   lda UNID                ; "UN": the Ultimate Net driver is running
        cmp #'U'
        bne sw
        lda UNID+1
        cmp #'N'
        bne sw
        lda #<nname
        sta ptr2
        lda #>nname
        sta ptr2+1
        bne go                  ; (the high byte isn't 0)
sw:     lda #<sname
        sta ptr2
        lda #>sname
        sta ptr2+1
go:     ldx NLEN
        ldy #0
cpn:    lda (ptr2),y
        beq done
        sta NAME,x
        inx
        iny
        bne cpn
done:   stx NLEN
        jmp TRAMP

sname:  .asciiz "++ ZMODEM.SW"
nname:  .asciiz "++ ZMODEM.NET"

; ---- runs at $0200: the LOAD overwrites the code above ---------------------
        .segment "TRAMP"
tramp:  lda #0                  ; no "SEARCHING FOR" messages
        jsr SETMSG
        lda #1
        ldx DEVNO
        ldy #0                  ; SA 0: load to the address given below
        jsr SETLFS
        lda NLEN
        ldx #<NAME
        ldy #>NAME
        jsr SETNAM
        jsr RSOFF
        lda #0
        ldx #<$c000
        ldy #>$c000
        jsr LOAD
        jsr RSON                ; keeps the carry, as Image relies on
        bcs fail
        ldx SAVX                ; the call goes on in the real module
        ldy SAVY
        jmp $c000
fail:   rts                     ; no such file: $C000 is still this stub
