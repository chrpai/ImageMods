; ---------------------------------------------------------------------------
; ++ ZMODEM  -  Zmodem protocol module for Image BBS v3.0
;
; Loads at $C000 like "++ XMODEM" / "++ PUNTER" and is called from BASIC
; with &,16,n (ML dispatches &16 straight to $C000 with X = n).
;
;   &,16      X=0  send the file open on logical file 2
;   &,16,1    X=1  receive into the file open on logical file 2
;   &,16,2    X=2  batch send: offer file named in an$ (an$="" ends batch)
;   &,16,3    X=3  batch receive: wait for next file, name -> an$ ("" = end)
;   &,16,4,f  X=4  set option byte (Y=f)
;   X=$FF          sets a%=1  (same as ++ XMODEM; meaning is a guess)
;   other          a% = option byte
;
; Results (same variables ++ XMODEM sets):
;   a%  = Commodore blocks (bytes/254, rounded up; Image stores it as the
;         file's size), b% = bad/retried, rc = bytes moved
;   (BASIC turns rc into blocks:  b=-(rc<>0)*INT(rc/254+.999) )
;
; Design notes
;  * Single 512 byte buffer. Receiver advertises a 512 byte buffer and no
;    full-duplex, so senders end every 512 bytes with ZCRCW and wait for
;    ZACK while we write to disk.  As sender we do the same: one subpacket,
;    ZCRCW, wait for ZACK.  So a ZRPOS can only ask for the buffer we hold.
;  * CRC-16 only (we never advertise CANFC32, and refuse ZBIN32 headers).
;  * Crash-recovery (ZRPOS > 0 on start) is honoured when sending by
;    reading and discarding bytes; receiving always starts at 0.
; ---------------------------------------------------------------------------

; ---- Image BBS / C64 entry points (taken from ++ XMODEM) -------------------
mlcall   = $cd03        ; A = & function number, X/Y = args
AMP_GETC = $04          ; &,4   : read one modem byte -> A
AMP_GETV = $1d          ; &,29  : variable X descriptor -> $61..$65
AMP_SETV = $1e          ; &,30  : $61..$65 -> variable X
AMP_FLAG = $34          ; &,52,flag,op : flag 16 = 7-bit modem mask
V_AN     = $00          ; an$
V_RC     = $11          ; rc   (float)
V_AP     = $1e          ; a%
V_BP     = $1f          ; b%
shflag   = $028d        ; 2 = C= key down -> abort
carrier  = $1307        ; bit 3 set = carrier present (as ++ XMODEM)
RSDRV    = $0800        ; ML.RS232 jump table (SwiftLink variant checked)
RSCMD    = $081a        ; driver's 6551 command byte: $09 RTS on, $03 RTS off
DIAGS    = $0608        ; screen row 13, col 0-1: early-write diagnostics
rshead   = $029b        ; driver ring buffer head / tail (128 bytes at $0b00)
rstail   = $029c
jiffy    = $03c5        ; Image IRQ ticks once per frame
namebuf  = $ce77        ; ML scratch used by ++ XMODEM to return an$
statln   = $0658        ; screen row 15: " Good: 00000  Bad: 00000  Bytes: 000000"
timeln   = $0641        ; screen row 14, col 17: "00:00:00"
.ifdef NET
REUCMD   = $df01        ; REU (C64 Ultimate: enable it, big enough for
REUC64   = $df02        ; the largest download)
REUADR   = $df04
REULEN   = $df07
REUCTL   = $df0a
REUSTASH = $90          ; execute now, C64 -> REU
REUFETCH = $91          ; execute now, REU -> C64
.endif
CHKIN    = $ffc6
CHKOUT   = $ffc9
CHRIN    = $ffcf
CHROUT   = $ffd2
CLRCHN   = $ffcc
READST   = $ffb7
INT2FP   = $bc4f        ; BASIC ROM: mantissa $62..$65 + X exp -> FAC
FAC      = $61
bp       = $b0          ; zero page pointer (also used by ++ XMODEM)

; ---- Zmodem constants -------------------------------------------------------
ZPAD = $2a
ZDLE = $18
XON  = $11
ZRQINIT = 0
ZRINIT  = 1
ZSINIT  = 2
ZACK    = 3
ZFILE   = 4
ZSKIP   = 5
ZNAK    = 6
ZABORT  = 7
ZFIN    = 8
ZRPOS   = 9
ZDATA   = 10
ZEOF    = 11
ZFERR   = 12
ZCRC    = 13
ZCHALL  = 14
ZCAN    = 16
ZCRCE = $68
ZCRCG = $69
ZCRCQ = $6a
ZCRCW = $6b
.ifdef DIAG
BUFLEN = 256                    ; diagnostic build: $0500-$05FF holds the log
.else
BUFLEN = 512
.endif
BUF    = $0400          ; screen rows 0-12. ++ XMODEM also writes its block
                        ; data here; the transfer display blanks these rows.
                        ; (No room for a buffer inside $C000-$CAFF.)

        .segment "CODE"
; ---------------------------------------------------------------------------
entry:  inx
        beq fn_ff
        dex
        beq go_send
        dex
        beq go_recv
        dex
        beq go_shdr
        dex
        beq go_rhdr
        dex
        bne fn_get
        tya                     ; &,16,4,f: bit 0 = telnet unless f
        eor #2                  ; has 2; bit 1 = skip the size count
        lsr                     ; when f has 4
        sta option
        rts
.ifdef LOGB
go_send:                        ; upload-only log build: no sending
go_shdr: rts
.else
go_send: jmp tx_file
go_shdr: jmp tx_hdr
.endif
go_recv: jmp rx_file
go_rhdr: jmp rx_hdr
fn_ff:  lda #1
        bne fn_set
fn_get: lda option
fn_set: sta FAC+1
        lda #0
        sta FAC
        ldx #V_AP
        jmp setvar

; ---------------------------------------------------------------------------
; Common start / finish
; ---------------------------------------------------------------------------
begin:  tsx                     ; remember SP below our return address
        inx
        inx
        stx savesp
        ldy #3                  ; save and clear 7-bit mask (flag 16)
        jsr flg
        lda FAC+1
        sta saveflg
        ldy #0
        jsr flg
        ldx #7
        lda #0
:       sta good,x              ; good, bad, pos cleared
        dex
        bpl :-
        sta errrun
.ifdef LOGB
        sta lgn
        sta lgw
.endif
        ldy #3                  ; reset TOD clock (hours first)
:       sta $dd08,y
        dey
        bpl :-
.ifdef DIAG
        jsr dginit
.endif
        lda #1                  ; turbo on ($D030 bit 0, as Image does
        sta $d030               ; when it blanks the screen)
        rts

; abort: reached from anywhere (stack reset). Cancel remote, report 0 bytes.
abort:  ldx savesp
        txs
.ifdef DIAG
        lda #$ff                ; event: abort
        jsr dgev
.endif
        lda #$18                ; 10 x CAN
        ldx #10
:       jsr putc
        dex
        bne :-
        lda #0
        ldx #7
:       sta pos,x               ; pos, txon, rxon, rxgot, txgo
        dex
        bpl :-
        ; fall into finish

finish:
.ifdef DIAG
        jsr dgwrite
.endif
.ifdef LOGB
        jsr lgwrite
.endif
        lda $03c6               ; turbo back to Image's setting
        sta $d030
        jsr rstflg
        ldx #2                  ; a% = Commodore blocks = bytes/254
:       lda pos,x               ; rounded up (Image stores a% as the
        sta $62,x               ; file's block count)
        dex
        bpl :-
        lda #254
        jsr divq
        cmp #1                  ; C=1: part block left
        lda $62
        adc #0
        sta FAC+1
        lda $63
        adc #0
        sta FAC
        ldx #V_AP
        jsr setvar
        lda bad                 ; b% = bad
        sta FAC+1
        lda bad+1
        sta FAC
        ldx #V_BP
        jsr setvar
        lda pos                 ; rc = pos (24 bit) as packed float
        sta $64
        lda pos+1
        sta $63
        lda pos+2
        sta $62
        lda #0
        sta $65
        ldx #$98
        lda $62
        ora $63
        ora $64
        bne fn1
        tax                     ; 0: exponent 0
        beq fn3
fn1:    bit $62                 ; normalise
        bmi fn2
        asl $64
        rol $63
        rol $62
        dex
        bne fn1
fn2:    lda $62
        and #$7f                ; positive
        sta $62
fn3:    stx FAC
        ldx #V_RC
setvar: lda #AMP_SETV
        jmp mlcall

; divq: $62-$64 /= A, remainder in A
divq:   sta tmp+11
        lda #0
        ldx #24
dv1:    asl $62
        rol $63
        rol $64
        rol a
        bcs dv2
        cmp tmp+11
        bcc dv3
dv2:    sbc tmp+11              ; C=1 here
        inc $62
dv3:    dex
        bne dv1
        rts

; ---------------------------------------------------------------------------
; Modem I/O
; ---------------------------------------------------------------------------
.ifdef NET
putc:   jmp RSDRV+$0c           ; send A raw: the network driver's put, as
                                ; Image's CHROUT to the modem calls it
                                ; (keeps A, X, Y)
.else
putc:   pha                     ; send A raw
        stx tmp
        ldx #$83                ; logical file 131 = modem
        jsr CHKOUT
        pla
        pha
        jsr CHROUT
.ifndef NET   ; (Ultimate Net: the driver and relay escape $FF themselves)
        pla
        pha
        cmp #$ff                ; telnet mode: send $FF as IAC IAC
        bne :+
        lda option
        lsr
        bcc :+
        lda #$ff
        jsr CHROUT
:
.endif
        jsr CLRCHN
        ldx tmp
        pla
        rts
.endif

; getc: C=0 A=byte; C=1 timeout after tmo seconds. Preserves X,Y.
; getc: like getraw, but in telnet mode (option bit 0) turns IAC IAC back
; into $FF and drops other telnet commands (IAC x, IAC WILL/WONT/DO/DONT y).
.ifdef NET
getc:
.else
getc:   jsr getraw
        bcs gtx
        cmp #$ff
        bne gtok
        pha
        lda option
        lsr
        pla
        bcc gtok
        jsr getraw              ; byte after IAC
        bcs gtx
        cmp #$ff
        beq gtok                ; IAC IAC = data $FF
        cmp #$fb
        bcc getc                ; 2-byte command: drop
        jsr getraw              ; WILL/WONT/DO/DONT + option: drop
        jmp getc
gtok:   clc
gtx:    rts
.endif

getraw: stx tmp+2
        sty tmp+3
        lda tmo
        sta tcnt
        lda #0
        sta jiffy
gc1:    lda shflag              ; C= key aborts
        cmp #2
        beq gcab
        lda carrier
        and #$08
        beq gcabd
        inc stcnt               ; clock update every 256 polls
        bne :+
        jsr showtime
:       jsr RSDRV+3             ; what &,4 does, minus its ~100-cycle
        sec                     ; dispatcher: re-enable modem receive,
        jsr RSDRV+9             ; then read a byte (C=1: none)
.ifdef DIAG
        bcs :+
        jsr dgbyte
        clc
        bcc gcx
:
.else
        bcc gcx                 ; C=0: byte in A.  C=1: nothing waiting.
.endif
        lda jiffy
        cmp #60
        bcc gc1
        lda #0
        sta jiffy
        dec tcnt
        bne gc1
.ifdef DIAG
        lda #$f1                ; event: timeout
        jsr dgev
.endif
        sec
gcx:    ldx tmp+2
        ldy tmp+3
        rts
.ifdef DIAG
gcabd:  lda #$fb                ; event: carrier lost
        .byte $2c
gcab:   lda #$fa                ; event: C= key
        jsr dgev
.else
gcabd:
gcab:
.endif
        jmp abort

; getnx: getc, but drop XON/XOFF
getnx:  jsr getc
        bcs :+
        pha
        and #$7f
        cmp #$11
        beq gnx
        cmp #$13
        beq gnx
        pla
        clc
:       rts
gnx:    pla
        jmp getnx

; zputc: send A with ZDLE escaping
zputc:  cmp #ZDLE
        beq zesc
        pha
        and #$7f
        cmp #$10
        beq zesc1
        cmp #$11
        beq zesc1
        cmp #$13
        beq zesc1
        pla
        jmp putc
zesc1:  pla
zesc:   pha
        lda #ZDLE
        jsr putc
        pla
        eor #$40
        jmp putc

; zdlread: C=0 A=byte (zfe=0) or frame end (zfe=ZCRCx). C=1 timeout/garbage
zdlrd:  lda #0
        sta zfe
        jsr getnx
        bcs zdx
        cmp #ZDLE
        beq zd1
        clc
zdx:    rts
zd1:    lda #4
        sta cancnt
zd2:    jsr getnx
        bcs zdx
        cmp #ZDLE
        bne zd3
        dec cancnt              ; ZDLE x5 = remote cancel
        bne zd2
.ifdef DIAG
        lda #$fc                ; event: remote sent CANs
        jsr dgev
.endif
        jmp abort
zd3:    cmp #ZCRCE
        bcc zd5
        cmp #ZCRCW+1
        bcs zd4
        sta zfe
        clc
        rts
zd4:    cmp #$6d                ; ZRUB1 (SyncTERM's $FF in telnet mode;
                                ; ZRUB0 for $7F is never sent)
        bne zd5
        lda #$ff
        clc
        rts
zd5:    pha
        and #$60
        cmp #$40
        bne zdbad
        pla
        eor #$40
        clc
        rts
zdbad:  pla
        sec
        rts

; ---------------------------------------------------------------------------
; CRC-16/XMODEM, bitwise. A = byte. Preserves A,X,Y.
; ---------------------------------------------------------------------------
crcclr: lda #0
        sta crch
        sta crcl
        sta disc
        rts
crcupd: pha                     ; table-free CRC-16/CCITT (G. Cook)
        stx tmp+4
        eor crch
        sta crch
        lsr
        lsr
        lsr
        lsr
        tax
        asl
        eor crcl
        sta crcl
        txa
        eor crch
        sta crch
        asl
        asl
        asl
        tax
        asl
        asl
        eor crch
        sta crcy
        txa
        rol
        eor crcl
        sta crch
        lda crcy
        sta crcl
        ldx tmp+4
        pla
        rts

; ---------------------------------------------------------------------------
; Header send.  hdr = type, hdr+1..4 = ZP0..ZP3
; ---------------------------------------------------------------------------
; sethdr: A = type, header position = pos (also used for 0 args via clrarg)
setpos: ldx #3
:       lda pos,x
        sta hdr+1,x
        dex
        bpl :-
        rts
clrarg: lda #0
        ldx #3
:       sta hdr+1,x
        dex
        bpl :-
        rts

sendh0: sta hdr                 ; A = type, args 0
        jsr clrarg
sendhex:
.ifdef DIAG
        lda hdr
        ora #$80
        jsr dgev
.endif
.ifdef LOGB
        lda hdr                 ; 'S': hex header sent (type)
        sta lgs
        lda #$13
        jsr lgev
        ldx #$83                ; 'O': output device after CHKOUT 131
        jsr CHKOUT              ; ('P' if CHKOUT failed)
        lda #$0f
        bcc :+
        lda #$10
:       ldx $9a
        stx lgs
        jsr lgev
        jsr CLRCHN
        lda $de01               ; 'U': 6551 status, $de02 readback
        sta lgs
        lda #$15
        jsr lgev
.endif
        lda #ZPAD
        jsr putc
        jsr putc
        lda #ZDLE
        jsr putc
        lda #$42                ; 'B'
        jsr putc
        jsr crcclr
        ldy #0
:       lda hdr,y
        jsr crcupd
        jsr puthex
        iny
        cpy #5
        bne :-
        lda crch
        jsr puthex
        lda crcl
        jsr puthex
        lda #$0d
        jsr putc
        lda #$8a
        jsr putc
        lda hdr                 ; no XON after ZACK/ZFIN: SyncTERM's
        cmp #ZFIN               ; sender warns "unexpected back-channel
        beq :+                  ; data" for each one
        cmp #ZACK
        beq :+
        lda #XON
        jmp putc
:       rts

puthex: pha
        lsr
        lsr
        lsr
        lsr
        jsr ph1
        pla
        pha
        and #$0f
        jsr ph1
        pla
        rts
ph1:    cmp #10
        bcc :+
        adc #$26                ; 10 -> 'a' ($61): 10+$26+1+$30
:       adc #$30
        jmp putc

sendbin:
.ifdef DIAG
        lda hdr
        ora #$c0
        jsr dgev
.endif
        lda #ZPAD
        jsr putc
        lda #ZDLE
        jsr putc
        lda #$41                ; 'A'
        jsr putc
        jsr crcclr
        ldy #0
:       lda hdr,y
        jsr crcupd
        jsr zputc
        iny
        cpy #5
        bne :-
sendcrc: lda crch
        jsr zputc
        lda crcl
        jmp zputc

; send data subpacket: BUF, length dlen, end type in A
senddata:
        sta tmp+5
        jsr crcclr
        jsr bpbuf
sd1:    lda bp
        cmp dend
        lda bp+1
        sbc dend+1
        bcs sd2
        lda (bp),y
        jsr crcupd
        jsr zputc
        inc bp
        bne sd1
        inc bp+1
        bne sd1
sd2:    lda #ZDLE
        jsr putc
        lda tmp+5
        jsr crcupd
        jsr putc
        jsr sendcrc
        lda tmp+5
        cmp #ZCRCW
        bne :+
        lda #XON
        jsr putc
:       rts

; ---------------------------------------------------------------------------
; Header receive -> hdr. C=0 ok, C=1 timeout / bad CRC / too much garbage
; ---------------------------------------------------------------------------
gethdt: sta tmo                 ; A = timeout (s).  OK: C=0, A = type
gethdr: lda #0
        sta tmp+6               ; garbage counter (x256 bytes)
        sta tmp+7
gh0:    jsr getnx
        bcs ghx
        cmp #ZPAD
        beq gh1
        cmp #$18                ; bare CANs: count via zdlrd path
        bne ghg
        jsr zd1                 ; treats following CANs as cancel request
ghg:    inc tmp+7
        bne gh0
        inc tmp+6
        lda tmp+6
        cmp #16                 ; give up after 4K of garbage
        bcc gh0
        sec
ghx:    rts
gh1:    jsr getnx
        bcs ghx
        cmp #ZPAD
        beq gh1
        cmp #ZDLE
        bne ghg
        jsr getnx
        bcs ghx
        cmp #$41
        beq ghbin
        cmp #$42
        beq ghhex
        bne ghg                 ; 'C' (ZBIN32) and others unsupported
ghbin:  jsr crcclr
        ldy #0
:       jsr zdlrd
        bcs ghx
        ldx zfe
        bne ghbad
        jsr crcupd
        sta hdr,y
        iny
        cpy #5
        bne :-
        jsr zdlrd
        bcs ghx
        jsr crcupd
        jsr zdlrd
        bcs ghx
        jsr crcupd
ghchk:  lda crch
        ora crcl
        bne ghbad
.ifdef DIAG
        lda hdr                 ; event: good header (or E0 + type = data)
        jsr dgev
.endif
.ifdef LOGB
        lda hdr                 ; 'H': header received (type)
        sta lgs
        lda #$08
        jsr lgev
.endif
        lda hdr
        clc
        rts
ghbad:
.ifdef DIAG
        lda #$f0                ; event: bad CRC
        jsr dgev
.endif
        sec
        rts
ghhex:  jsr crcclr
        ldy #0
:       jsr gethex
        bcs ghx
        jsr crcupd
        sta hdr,y
        iny
        cpy #7
        bne :-
        jsr getc                ; CR
        bcs ghchk
        cmp #$0d
        bne ghchk
        jsr getc                ; LF
        jmp ghchk

gethex: jsr gh2
        bcs :+
        asl
        asl
        asl
        asl
        sta tmp+8
        jsr gh2
        bcs :+
        ora tmp+8
:       rts
gh2:    jsr getnx
        bcs :+
        cmp #$3a
        bcc gh3                 ; '0'..'9'
        and #$df                ; a-f / A-F
        sbc #$37                ; 'A'-10 (C=1 here)
        .byte $2c
gh3:    sbc #$2f                ; C=0 here: subtract $30
        cmp #16
:       rts                     ; C=1 if not a hex digit

; ---------------------------------------------------------------------------
; Data subpacket receive into BUF.  C=0 ok (dend = end ptr, zfe = type)
; ---------------------------------------------------------------------------
recvdata:
        jsr crcclr
        jsr bpbuf
rd1:    jsr zdlrd
        bcs rdx
        ldx zfe
        bne rd2
        ldx bp+1
        cpx #>(BUF+BUFLEN)
        bcc rd1s
        jsr half                ; buffer full mid-subpacket
        bcs rdx
rd1s:   jsr crcupd
        sta (bp),y
        inc bp
        bne rd1
        inc bp+1
        bne rd1
rd2:
        ldx disc                ; discarding: data ends at BUF+512
        beq :+
        dec bp
:       ldx zfe
        jsr crcupd
        stx lastfe
        jsr zdlrd
        bcs rdx
        jsr crcupd
        jsr zdlrd
        bcs rdx
        jsr crcupd
        jsr bpdend
.ifdef DIAG
        lda #$e0
        jsr dgev
.endif
        jmp ghchk
rdbad:  sec
rdx:    rts

; half: BUF is full inside a data subpacket.  SyncTERM and sz send 1K
; subpackets even though ZRINIT asks for 512, and there is only room for 512.
; So the first 512 bytes go to disk now, before the CRC is known.
;  * Image's RS232 driver turns receive off and asserts RTS whenever a disk
;    channel is opened through it, so bytes arriving then are lost.  Instead
;    we drop RTS ourselves, wait until the line has been quiet for 3 frames
;    (the bytes still on the way land in the driver's 128-byte ring), and
;    write through the driver's saved Kernal CHKOUT/CLRCHN, which leaves
;    receive alone.  Only done for the SwiftLink driver (checked by its
;    jump table and 6551 command byte, since builds differ by a byte or so); if the ring nearly fills while we wait, or another driver
;    is loaded, keep the first 512, drop the rest and ZRPOS (disc=1).
;    The ring is often near its 120-byte RTS mark already (we read slower
;    than 38400 baud), so only a ring about to wrap counts as "not stopping".
;  * If the subpacket's CRC then fails, the 512 bytes on disk can't be
;    trusted or taken back, so the transfer is aborted (chk=1 in rferr).
;    That shouldn't happen: nothing touches the disk while bytes can arrive.
; A = byte, kept.  C=1 = error.
half:   pha
        lda rdm
        beq hfbad               ; header/skip subpackets: overflow = error
        lda disc
        bne hfdisc
        lda chk
        bne hfbad               ; second flush in one subpacket: error
.ifdef NET
        jsr bpdend              ; Ultimate Net: write the first 512 now. The
        inc chk                 ; driver reads nothing while the disk is
        jsr writebuf            ; busy, so the rest waits in TCP
        jsr addpos
        jmp hfok
.else
        jsr quiet
        bcc hflush
.endif
hfdrop: inc disc                ; keep the first 512 (CRC still checks all
        bne hfkeep              ; of it), drop the rest, ZRPOS past the 512
hfdisc: dec bp                  ; dropped bytes all land on $0600
        beq hfkeep              ; bp $0601 -> $0600: Z=1
.ifndef NET
hflush: jsr bpdend
        jsr rawwr
        jsr addpos
.endif
hfok:   jsr bpbuf
hfkeep: pla
        clc
        rts
hfbad:  pla
        sec
        rts

.ifndef NET   ; SwiftLink driver only (not in the Ultimate Net build)
; rawwr: write BUF..dend to disk with RTS held off and receive left on.
rawwr:  inc chk                 ; chk=1 also makes wbody use Kernal CHROUT
.ifdef LOGB
        lda rshead
        sec
        sbc rstail
        and #$7f
        sta lgs
        lda jiffy
        sta tmp+15
.endif
        ldx #2
        jsr RSDRV+$28           ; Kernal CHKOUT, saved by the driver
        jsr wbody
        jsr RSDRV+$2b           ; Kernal CLRCHN
        lda rscsv               ; RTS back as it was.  The driver only
        sta RSCMD               ; restores it itself while draining a
        jsr RSDRV+3             ; nearly full ring.
.ifdef LOGB
        lda #$17                ; 'W': ring fill before / after the write
        jmp lgev
.else
        rts
.endif

; quiet: SwiftLink driver only. Drop RTS and wait until no byte has come in
; for 3 frames.  C=0 quiet, C=1 not possible (other driver, or ring filling).
; swchk: Z=1 if the SwiftLink driver is loaded
swchk:  lda RSDRV+$28           ; driver installed: JMP to the saved Kernal
        cmp #$4c                ; CHKOUT at $0828 and CLRCHN at $082b
        bne :+
        lda RSDRV+$2b
        cmp #$4c
        bne :+
        lda RSCMD               ; 6551 command byte: $09 (RTS on) or $03
        and #$f5                ; (RTS off) in the SwiftLink driver
        cmp #$01
:       rts
quiet:
        jsr swchk
        bne qdrv
        lda RSCMD
        sta rscsv
        lda #$03                ; RTS off (receive stays on)
        sta RSCMD
        jsr RSDRV+3
.ifdef LOGB
        lda rshead
        sec
        sbc rstail
        and #$7f
        sta lgs
        lda jiffy
        sta tmp+15
.endif
hfq0:   ldx #0                  ; 1024 polls with no new byte: about
        ldy #4                  ; 2 ms at 16 MHz, 32 ms at 1 MHz (the
hfq1:   lda rshead              ; Ultimate stops at once)
        cmp tmp+14
        sta tmp+14
        bne hfq0                ; a byte came in: start again
        sec
        sbc rstail
        and #$7f
        cmp #126                ; ring about to wrap (the driver doesn't
        bcs qfull               ; catch that): the sender is not stopping
        dex
        bne hfq1
        dey
        bne hfq1
        clc
        rts
.ifdef LOGB
qdrv:   lda #$04                ; 'D': not the SwiftLink driver
        bne qbad
qfull:  lda #$06                ; 'F': ring filled while waiting
qbad:   jsr lgev
.else
qdrv:                           ; not the SwiftLink driver
qfull:                          ; ring filled while waiting
.endif
        sec
        rts

.endif

; ---------------------------------------------------------------------------
; Screen counters + clock (row 14/15 of Image transfer display)
; ---------------------------------------------------------------------------
incgood: lda #0
        sta errrun
        inc good
        bne :+
        inc good+1
:       ldx #11
        bne incdig
incbad: inc bad
        bne :+
        inc bad+1
:       ldx #23
        inc errrun
        lda errrun
        cmp #16                 ; 16 errors in a row -> give up
        bcc incdig
        jmp abort
incd6:
incdig: ldy #6                  ; 6 digits: Good/Bad are 5 wide, but
                                ; they never reach 100000
:       inc statln,x
        lda statln,x
        cmp #$3a
        bne :+
        lda #$30
        sta statln,x
        dex
        dey
        bne :-
:       rts

; show bytes as 6 digits at row 15 col 33..38
showbytes:                      ; X/Y = bytes added (lo/hi): count them
sb1:    txa                     ; into the 6 screen digits one by one
        bne sb2
        tya
        beq sbx
        dey
sb2:    dex
        stx tmp+9
        sty tmp+10
        ldx #38
        jsr incd6
        ldx tmp+9
        ldy tmp+10
        jmp sb1
sbx:    rts

showtime:
        ldx #0
        ldy #3
st1:    lda $dd08,y
        pha
        lsr
        lsr
        lsr
        lsr
        jsr st3
        pla
        and #$0f
        jsr st3
        dey
        beq st2
        lda #$3a
        jsr st4
        bne st1
st2:    lda $dd08               ; unlatch TOD
        rts
st3:    ora #$30
st4:    sta timeln,x
        inx
        rts

; ---------------------------------------------------------------------------
; Disk I/O on logical file 2
; ---------------------------------------------------------------------------
; fillbuf: read up to 1K into BUF -> dend; sets eof
fillbuf: jsr bpbuf
        lda eof
        bne fbx
.ifdef NET
        lda reu
        bne fbreu
fbdisk: jsr bpbuf
.endif
        ldx #2
        jsr CHKIN
        ldy #0
fb1:    jsr CHRIN
        sta (bp),y
        inc bp
        bne :+
        inc bp+1
:       jsr READST
        bne fbeof
        lda bp+1
        cmp #>(BUF+BUFLEN)
        bcc fb1
        bcs fb2
fbeof:  lda #1
        sta eof
fb2:    jsr CLRCHN
fbx:
bpdend: lda bp
        sta dend
        lda bp+1
        sta dend+1
        rts

.ifdef NET
; next block from the REU copy (scan made it): 512 bytes, or what is fsz
fbreu:  sec                     ; left = size - rpos
        lda fsz
        sbc rpos
        tax
        lda fsz+1
        sbc rpos+1
        tay
        lda fsz+2
        sbc rpos+2
        bne fr2
        cpy #>BUFLEN
        bcc fr1
        bne fr2
        txa
        beq fr1                 ; exactly 512 left
fr2:    ldx #<BUFLEN
        ldy #>BUFLEN
        bne fr3
fr1:    inc eof                 ; this is the last (maybe empty)
fr3:    stx dend                ; dend = BUF + length (BUF page aligned)
        tya
        clc
        adc #>BUF
        sta dend+1
        cmp #>BUF
        bne :+
        txa
        beq frx                 ; nothing left
:       lda #REUFETCH
        jmp rdma
frx:    rts
.endif

bpbuf:  lda #<BUF
        sta bp
        lda #>BUF
        sta bp+1
        ldy #0
        rts

; writebuf: write BUF..dend to file 2
writebuf:
        ldx #2
        jsr CHKOUT
        jsr wbody
        jmp CLRCHN
wbody:  jsr bpbuf
wb1:    lda bp
        cmp dend
        lda bp+1
        sbc dend+1
        bcs wb2
        lda (bp),y
        jsr wout
        inc bp
        bne wb1
        inc bp+1
        bne wb1
wb2:    rts
; wout: CHROUT.  During an early write (chk=1) skip Image's CHROUT hook
; (into its code under ROM, which may switch RS232 receive off) and call
; the Kernal's own CHROUT through the ROM vector table ($fd30 + $12).
wout:   ldx chk
        bne :+
        jmp CHROUT
:       jmp ($fd42)

; pos += (dend - BUF)
addpos: sec
        lda dend
        sbc #<BUF
        tax
        lda dend+1
        sbc #>BUF
        tay
        clc
        txa
        adc pos
        sta pos
        tya
        adc pos+1
        sta pos+1
        bcc :+
        inc pos+2
:       jmp showbytes

; cmppos: Z=1 if hdr+1..3 == pos
cmppos: ldx #2
:       lda hdr+1,x
        cmp pos,x
        bne :+
        dex
        bpl :-
        lda #0
:       rts

; ===========================================================================
; RECEIVE
; ===========================================================================
; SwiftLink: 16K buffer + CANFDX|CANOVIO, so the sender streams (ZCRCG)
; and we hold it off with RTS while writing.  Else: 512, no overlap.
sendrinit:
        jsr clrarg
.ifndef NET   ; (Ultimate Net: always. TCP holds the sender back while we
        jsr swchk               ; write to disk, as RTS does on a SwiftLink)
        bne :+
.endif
.ifdef NET
        lda #>8192              ; buffer 8K: SyncTERM waits 10 s for each
.else                           ; ZACK, and the network driver can be
        lda #>16384             ; slow to take data in (old drivers)
.endif                          ; buffer 16K: SyncTERM streams ZCRCG and
        sta hdr+2               ; ends every 16K with ZCRCW. With buffer 0
        lda #3                  ; it queued so much (TCP, Ultimate) that
        sta hdr+4               ; our ZRINIT after ZEOF came >10 s late.
        bne :++                 ; ZF0: CANFDX | CANOVIO
:       lda #>BUFLEN
        sta hdr+2
        lda #0
:       sta strm
        lda #ZRINIT
        sta hdr
        jmp sendhex

sendpos: sta hdr                ; A = type, args = pos
        jsr setpos
        jmp sendhex

; rx_wait: wait for ZFILE or ZFIN.  C=0 got file (name in BUF), C=1 got ZFIN
rx_wait:
        lda #10
        sta retry
        lda rxon
        bne rw1
        lda #1
        sta rxon
rw0:    jsr sendrinit
rw1:    lda #10
        jsr gethdt
        bcs rwerr
        cmp #ZFILE
        beq rwfile
        cmp #ZFIN
        beq rwfin
        cmp #ZSINIT
        bne rw0                 ; ZRQINIT, stray ZEOF/ZDATA ...: re-init
        jsr recvdata            ; attention string - ignored
        bcs rwerr
        lda #ZACK
        jsr sendh0
        jmp rw1
rwfile: jsr recvdata
        bcs rwerr
        clc
        rts
rwfin:  jsr finack
        sec
        rts
rwerr:  dec retry
        bne rw0
        jmp abort

; answer ZFIN with ZFIN and eat "OO"
finack: lda #ZFIN
        jsr sendh0
        lda #2
        sta tmo
        jsr getnx
        jsr getnx
        lda #0
        sta rxon
        rts

; &,16,3 : batch receive header
rx_hdr: jsr begin
        jsr rx_wait
        bcc :+
        jmp rhend
:       lda #1
        sta rxgot
        ldy #0                  ; find name start (after last '/') and end
        sty tmp+12
rs1:    lda BUF,y
        beq rs2
        iny
        cpy #$ff
        bne rs1
rs2:    ldx #0                  ; ends in ".prg"? -> ",p" else ",s" (guess)
        stx tmp+13
        tya
        sec
        sbc tmp+12
        cmp #5
        bcc rs4
        ldx #3
:       dey
        lda BUF,y
        ora #$20                ; any case
        cmp prgx,x
        bne rs4
        dex
        bpl :-
        inc tmp+13
        bne rs4
prgx:   .byte $2e,$70,$72,$67   ; ".prg" (ASCII)
rs4:
        ldx tmp+12              ; ASCII -> PETSCII, max 16 chars
        ldy #0
rh1:    lda BUF,x
        beq rh3
        cmp #$2c                ; ',' ends a CBM name
        beq rh3
        cmp #$41
        bcc rh2
        cmp #$5b
        bcs :+
        adc #$80                ; A-Z -> shifted
        bcc rh2
:       cmp #$61
        bcc rh2
        cmp #$7b
        bcs rh2
        sbc #$1f                ; a-z -> unshifted (C=1)
rh2:    sta namebuf,y
        inx
        iny
        cpy #16
        bcc rh1
rh3:    lda #$2c
        sta namebuf,y
        iny
        lda #$53                ; s
        ldx tmp+13
        beq :+
        lda #$50                ; p
:       sta namebuf,y
        iny
        bne rhset
rhend:  ldy #0
rhset:  sty FAC
        lda #<namebuf
        sta FAC+1
        lda #>namebuf
        sta FAC+2
        ldx #V_AN
        jsr setvar
        jsr fn_ff               ; a% = 1
rstflg: ldy saveflg              ; restore 7-bit mask
flg:    lda #AMP_FLAG
        ldx #16
        jmp mlcall

; &,16,1 : receive file into LFN 2
rx_file:
        jsr begin
        lda rxgot
        bne rf0
        lda #1
        sta single
        jsr rx_wait
        bcc rf0
        jmp finish              ; sender had nothing: 0 bytes = fail
rf0:    lda #0
        sta rxgot
        sta chk
rfpos:  lda #ZRPOS
        jsr sendpos
rfh:    lda #10
        jsr gethdt
        bcs rferr
        cmp #ZDATA
        beq rfdata
        cmp #ZEOF
        bne :+
        jmp rfeof
:       cmp #ZFILE
        beq rffile
        cmp #ZFIN
        bne rferr
        jsr finack
rfab:   jmp abort
rffile: jsr recvdata            ; repeated ZFILE: our ZRPOS was lost
        jmp rfpos
rferr:  lda chk                  ; bad subpacket after an early write
.ifdef LOGB
        beq :+
        lda #$01
        jsr lgev
        jmp abort
:
.else
        bne rfab
.endif
.ifdef LOGB
        lda #$05
        jsr lgev
.endif
        jsr incbad
        jmp rfpos
rfdata: jsr cmppos
        beq rfd1
rfskip: jsr recvdata            ; wrong position (sender still answering an
        bcs rferr               ; older ZRPOS): drop the data, and if the
        lda lastfe              ; sender now waits, tell it where we are
        cmp #ZCRCG
        beq rfskip
        cmp #ZCRCE
        beq rfh
        bne rfpos
rfd1:   lda #1
        sta rdm
        jsr recvdata
        lda #0
        sta rdm
        bcs rferr
        sta chk
.ifndef NET   ; (Ultimate Net: TCP holds the sender while we write)
        ldx strm                ; streaming: the sender may not wait
        beq rfwb                ; (ZCRCG/Q/E), so write with RTS held off
        jsr quiet
        bcs rfwq
        jsr rawwr
        jmp rfwd
rfwq:   inc disc                ; couldn't stop it: write anyway, then
.endif
rfwb:   jsr writebuf            ; ZRPOS in case bytes were lost
rfwd:   lda #0                  ; this subpacket's CRC was good
        sta chk
        jsr addpos
        jsr incgood
        lda disc                ; kept only the first 512: ask for the rest
        beq :+
        jmp rfpos
:
        lda lastfe
        cmp #ZCRCG
        beq rfd1
        cmp #ZCRCE
        beq rfhj
        pha
        lda #ZACK
        jsr sendpos
        pla
        cmp #ZCRCQ
        beq rfd1
rfhj:   jmp rfh                 ; ZCRCW
rfeof:  jsr cmppos
        bne rfhj                ; stale EOF, ignore
        jsr sendrinit
        lda single
        beq rfdone
        lda #5
        sta retry
rfe1:   lda #10                 ; single upload: finish the session
        jsr gethdt
        bcs rfe2
        cmp #ZFIN
        beq rfe3
        cmp #ZFILE
        bne rfe2
        jsr recvdata            ; more files offered: skip them
        lda #ZSKIP
        jsr sendh0
        jmp rfe1
rfe2:   jsr sendrinit
        dec retry
        bne rfe1
        beq rfdone
rfe3:   jsr finack
rfdone: lda #0
        sta single
        jmp finish

.ifndef LOGB
; ===========================================================================
; SEND
; ===========================================================================
; tx_start: handshake once per session
tx_start:
        lda txon
        bne tsx1
        lda #10
        sta retry
ts0:    lda #ZRQINIT            ; (no "rz\r": SyncTERM and other terminals
                                ; start on the ZRQINIT header itself)
        jsr sendh0
.ifdef NET
ts1:    lda #3                  ; resend after 3 s: SyncTERM sometimes
.else                           ; misses the first one after the long
ts1:    lda #10                 ; read into the REU
.endif
        jsr gethdt
        bcs tserr
        cmp #ZRINIT
        bne ts1                 ; (ZCHALL not supported)
        lda #1
        sta txon
tsx1:   rts
tserr:  dec retry
        bne ts0
        jmp abort

.ifdef NET
; scan: count the bytes of file 2, and keep a copy of it in the REU.
; With the C64 Ultimate's HyperSpeed Kernal a file read leaves the rest of
; the file pending in the Ultimate's command interface, and the network
; (Ultimate Net) needs that interface to send: reading and sending in turns
; would lose the file. So the whole file is read here, before anything is
; sent, and the transfer then sends from the REU. Without an REU: size 0
; (as f=4/6) and the file is read from disk while sending, which works with
; the SwiftLink and real drives.
scan:   lda #0
        sta eof                 ; (a batch header call comes with it stale)
        ldx #6
:       sta fsz,x               ; fsz, reu and rpos
        dex
        bpl :-
        lda #$55                ; REU there? (its registers keep what is
        sta REUC64              ; written; nothing at $DF02 otherwise)
        lda #$aa
        sta REUC64+1
        cmp REUC64+1
        bne scbig
        lda REUC64
        cmp #$55
        bne scbig
        jsr reu0                ; marker (the first two bytes of this
        ldx #<entry             ; module) at REU 0; if the file is bigger
        ldy #>entry             ; than the REU, the REU wraps over it
        lda #REUSTASH
        jsr dma
sc1:    jsr fbdisk              ; next block from disk
        lda dend+1              ; length = dend - BUF (BUF page aligned)
        sec
        sbc #>BUF
        tay
        ldx dend
        lda #REUSTASH
        jsr rdma                ; (rpos counts the bytes)
        lda eof
        beq sc1
        jsr reu0                ; marker still there?
        ldx #<tmp
        ldy #>tmp
        lda #REUFETCH
        jsr dma                 ; (REU address is 2 again: the file)
        lda tmp
        cmp entry
        bne scbig
        lda tmp+1
        cmp entry+1
        bne scbig
        ldx #2                  ; fsz = size, rpos back to the start
:       lda rpos,x
        sta fsz,x
        lda #0
        sta rpos,x
        dex
        bpl :-
        dec reu                 ; ($FF) send from the REU; fsz now
        lda #0                  ; counts what is left (ZFILE has it)
        sta eof
scx:    rts
scbig:  jmp abort               ; no REU, or the file is bigger than it

; REU address 0, length 2 (the marker)
reu0:   lda #0
        sta REUADR
        sta REUADR+1
        sta REUADR+2
        sta REUCTL              ; both addresses count up
        sta REULEN+1
        lda #2
        sta REULEN
        rts

; REU transfer: A = command, X/Y = C64 address (length and REU address set)
dma:    stx REUC64
        sty REUC64+1
        sta REUCMD
        rts

; A = command, X/Y = length: BUF <-> REU at 64K + rpos, rpos += length.
; The C64 Ultimate's REU address counter wraps at 512K during a transfer,
; so every block gets its REU address set here; the file's blocks are 512
; bytes from 64K on, so none crosses a 512K boundary.
rdma:   pha
        stx REULEN
        sty REULEN+1
        lda rpos
        sta REUADR
        txa
        clc
        adc rpos
        sta rpos
        lda rpos+1
        sta REUADR+1
        tya
        adc rpos+1
        sta rpos+1
        lda rpos+2
        tax
        inx
        stx REUADR+2
        adc #0
        sta rpos+2
        pla
        ldx #<BUF
        ldy #>BUF
        bne dma                 ; (always)

.else
; scan: count the bytes of file 2 (read the way fillbuf reads), then
; close it and open it again as dr$+an$ on the same device/SA.
scan:   lda #0
        ldx #2
:       sta fsz,x
        dex
        bpl :-
        lda option              ; f=4/6: no count, size 0 (instant start,
        and #2                  ; but SyncTERM says "Incomplete download"
        bne tsx1                ; and stops a batch after one file)
        ldx #2
        jsr CHKIN
sc1:    jsr CHRIN
        inc fsz
        bne :+
        inc fsz+1
        bne :+
        inc fsz+2
:       jsr READST
        beq sc1
        jsr CLRCHN
        ldx $98                 ; Kernal file table: find LFN 2
:       dex
        lda $0259,x
        cmp #2
        bne :-
        lda $0263,x
        pha                     ; device
        lda #2
        jsr $ffc3               ; CLOSE 2
        lda $7a                 ; name = the dr$+an$ Image opened, with
        pha                     ; dr$ rebuilt from dr%(bn+6): Image reset
        lda $7b                 ; dr$ to the system drive when it loaded
        pha                     ; sub.display.  BASIC evaluates it.
        lda #<nexp
        sta $7a
        lda #>nexp
        sta $7b
        lda $01
        pha
        lda #$37
        sta $01
        jsr $ad9e               ; FRMEVL
        jsr $b6a3               ; FRESTR: A = length, $22/$23 = text
        tax
        pla
        sta $01
        pla
        sta $7b
        pla
        sta $7a
        txa
        ldx $22
        ldy $23
        jsr $ffbd               ; SETNAM
        pla
        tax
        lda #2
        tay
        jsr $ffba               ; SETLFS 2,dev,2
        jmp $ffc0               ; OPEN
; MID$(STR$(DR%(BN+6)),2)+":"+AN$  (tokenised)
nexp:   .byte $ca,$28,$c4,$28,$44,$52,$25,$28,$42,$4e,$aa,$36,$29,$29
        .byte $2c,$32,$29,$aa,$22,$3a,$22,$aa,$41,$4e,$24,0

.endif

; tx_offer: build ZFILE subpacket from an$ and get the receiver's answer
tx_offer:
        ldx #V_AN
        lda #AMP_GETV
        jsr mlcall
        ldy #0
        lda FAC                 ; length
        bne to1
        rts
to1:    lda (FAC+1),y
        cmp #$2c
        beq to3
        cmp #$41
        bcc to2
        cmp #$5b
        bcs :+
        adc #$20                ; unshifted -> a-z
        bcc to2
:       and #$7f                ; shifted -> A-Z
to2:    sta BUF,y
        iny
        cpy FAC
        bcc to1
to3:    lda #0
        sta BUF,y
        iny
        pha                     ; 0 ends the digits
        ldx #2                  ; length field: file size in decimal
:       lda fsz,x
        sta $62,x
        dex
        bpl :-
:       lda #10
        jsr divq
        ora #$30
        pha
        lda $62
        ora $63
        ora $64
        bne :-
:       pla
        sta BUF,y
        iny
        tax
        bne :-
        sty dend                ; BUF is page aligned
        lda #>BUF
        sta dend+1
        lda #10
        sta retry
to4:    lda #ZFILE
        sta hdr
        jsr clrarg
        jsr sendbin
        lda #ZCRCW
        jsr senddata
to5:    lda #10
        jsr gethdt
        bcs to6
        cmp #ZRPOS
        beq to7
        cmp #ZSKIP
        beq to8
        cmp #ZNAK
        beq to4
        cmp #ZCRC               ; SyncTERM has part of the file: answer
        bne :+                  ; CRC 0, it won't match, SyncTERM skips
        jsr sendh0
        jmp to5
:       ora #2                  ; ZRINIT (repeat), ZSINIT, ZACK: wait,
        cmp #ZACK               ; resend on timeout
        beq to5
        bne to6a                ; ZABORT, ZFERR, ZFIN, ZCAN ...
to6:    dec retry
        bne to4
to6a:   jmp abort
to7:    lda hdr+1               ; resume request (ZRPOS > 0): skip file
        ora hdr+2
        ora hdr+3
        bne to8
        lda #1
        .byte $2c
to8:    lda #2
        sta txgo                ; 1 = go, 2 = skipped
toend:  rts

; &,16,2 : batch send header (an$ = name, "" = end of batch)
tx_hdr: jsr begin
        ldx #V_AN
        lda #AMP_GETV
        jsr mlcall
        lda FAC
        bne th1
        lda txon
        beq :+
        jsr tx_fin
:       jmp finish
th1:    jsr scan                ; count first: SyncTERM times out after
        jsr tx_start            ; 10 s once it has sent ZRINIT
        jsr tx_offer
        inc pos                 ; rc=1 so BASIC sees success (guess)
        jmp finish

; send ZFIN, wait for ZFIN, send "OO"
tx_fin: lda #5
        sta retry
tf1:    lda #ZFIN
        jsr sendh0
        lda #5
        jsr gethdt
        bcs tf2
        cmp #ZFIN
        beq tf3
tf2:    dec retry
        bne tf1
tf3:    lda #$4f
        jsr putc
        jsr putc
tf4:    lda #0
        sta txon
        rts

; &,16 : send file on LFN 2
tx_file:
        jsr begin
        lda #0
        sta eof
        lda txgo
        bne tx0
        lda #1                  ; no header call: single download
        sta single
        jsr scan
        jsr tx_start
        jsr tx_offer
tx0:    lda txgo
        cmp #1
        beq tx1
        jmp txend               ; skipped / nothing
.ifdef NET
; The file streams from the REU: one ZDATA header, then ZCRCG subpackets
; (ZCRCE on the last) with no waiting, so the round trip through the relay
; and the Internet no longer comes between blocks. Between subpackets a
; ZPAD or CAN coming in is read as a header: ZRPOS moves back to where the
; receiver wants it (the REU has the whole file).
tx1:    lda #0
        sta txgo
txn:    lda #1                  ; ZDATA header before the next subpacket
        sta nh
txl:    jsr fillbuf
        lda dend
        cmp #<BUF
        bne tx3
        lda dend+1
        cmp #>BUF
        beq txeof               ; nothing left
tx3:    lsr nh
        bcc tx4
        lda #ZDATA
        sta hdr
        jsr setpos
        jsr sendbin
tx4:    lda #ZCRCG
        ldx eof
        beq :+
        lda #ZCRCE              ; last one
:       jsr senddata
        jsr addpos
        jsr incgood
        lda #16                 ; 16 tries again after each subpacket
        sta retry
        lda shflag              ; C= key aborts
        cmp #2
        beq tx5b
        jsr RSDRV+3             ; anything from the receiver?
        sec
        jsr RSDRV+9
        bcs txq
        cmp #ZPAD
        beq :+
        cmp #$18                ; CAN
        bne txq                 ; (XON, CR, LF ...)
:       lda #2
        jsr gethdt
        bcs txq
        cmp #ZRPOS
        beq txr
        cmp #ZSKIP
        beq txend
txq:    lda eof
        beq txl
txeof:  lda #ZEOF                ; one ZEOF: SyncTERM sends no ZRINIT when
        jsr sendpos             ; the ZFILE size was 0 ("incomplete"), so
        lda #4                  ; a timeout here ends the session quietly
        jsr gethdt
        bcs te2
        cmp #ZRINIT
        beq txend
        cmp #ZSKIP
        beq txend
        cmp #ZRPOS
        bne te2
; ZRPOS: go back (or on) to where the receiver is
txr:    ldx #2
:       lda hdr+1,x
        sta pos,x
        sta rpos,x
        dex
        bpl :-
        lda #0
        sta eof
        jsr incbad
        dec retry
        beq tx5b
        jmp txn
tx5b:   jmp abort
.else
tx1:    lda #0
        sta txgo
txl:    jsr fillbuf
        lda dend
        cmp #<BUF
        bne tx2
        lda dend+1
        cmp #>BUF
        beq txeof               ; nothing left
tx2:    lda #16
        sta retry
tx3:    lda #ZDATA
        sta hdr
        jsr setpos
        jsr sendbin
        lda #ZCRCW
        jsr senddata
tx4:    lda #20
        jsr gethdt
        bcs tx5
        cmp #ZACK
        beq tx6
        cmp #ZRPOS
        beq tx7
        cmp #ZSKIP
        beq txend
        cmp #ZRINIT
        beq tx4                 ; leftover from ZFILE, ignore
        cmp #ZNAK
        beq tx5                 ; receiver saw a bad header: resend
        bne tx5a
tx7:    jsr cmppos
        bne tx6                 ; ZRPOS past our buffer start: treat as ack
tx5:    jsr incbad              ; resend this buffer
        dec retry
        bne tx3
tx5a:   jmp abort
tx6:    jsr addpos
        jsr incgood
        lda eof
        beq txl
txeof:  lda #ZEOF                ; one ZEOF: SyncTERM sends no ZRINIT when
        jsr sendpos             ; the ZFILE size was 0 ("incomplete"), so
        lda #4                  ; a timeout here ends the session quietly
        jsr gethdt
        bcs te2
        cmp #ZRINIT
        beq txend
        cmp #ZSKIP
        beq txend
.endif
te2:    jsr tf4
        jmp txe2
txend:  lda single
        beq txe2
        jsr tx_fin
txe2:   lda #0
        sta single
        jmp finish
.endif

.ifdef LOGB
; ---------------------------------------------------------------------------
; Upload log build.  Writes "zmlog" (SEQ) to device 8 drive 0 at the end of
; each call.  Layout: "ZMLOG2", driver bytes $0911 $0912 $081a, $0828-$082d,
; good (2), bad (2), pos (3), event bytes used (1), then 4-byte events:
;   code, ring fill when RTS went off, ring fill at the end, frames waited
;   codes (screen codes): $11 Q quiet + early write, $04 D not SwiftLink,
;   $06 F ring filled while waiting, $05 E error -> ZRPOS, $01 A abort
;   after an early write.
; ---------------------------------------------------------------------------
lgev:   stx tmp+13
        ldx lgn
        cpx #LGMAX
        bcc :+
        ldx #LGKEEP             ; full: keep the first events, then wrap
        inc lgw
:
        sta LG,x
        lda lgs
        sta LG+1,x
        lda rshead
        sec
        sbc rstail
        and #$7f
        sta LG+2,x
        lda jiffy
        sec
        sbc tmp+15
        sta LG+3,x
        txa
        clc
        adc #4
        sta lgn
lgx:    ldx tmp+13
        rts
lgwrite:
        lda RSCMD
        sta lghdr+6
        ldx #6
:       lda good,x              ; good, bad, pos (contiguous)
        sta lghdr+7,x
        dex
        bpl :-
        lda lgn
        sta lghdr+14
        lda lgw
        sta lghdr+15
        lda #9
        ldx #8
        ldy #9
        jsr $ffba               ; SETLFS 9,8,9
        lda #lgnme-lgnm
        ldx #<lgnm
        ldy #>lgnm
        jsr $ffbd               ; SETNAM
        jsr $ffc0               ; OPEN
        bcs lgw9
        ldx #9
        jsr CHKOUT
        bcs lgw8
        ldx #0
:       lda lghdr,x
        jsr CHROUT
        inx
        cpx #16
        bne :-
        ldx #0                  ; whole log (it may have wrapped)
:       lda LG,x
        jsr CHROUT
        inx
        cpx #LGMAX
        bne :-
lgw8:   jsr CLRCHN
lgw9:   lda #9
        jmp $ffc3               ; CLOSE
lgnm:   .byte "@0:ZMLOG,S,W"
lgnme:
lghdr:  .byte "ZMLOG5"
        .res 10

LGMAX = 128
LGKEEP = 32
.endif
.ifdef DIAG
; ---------------------------------------------------------------------------
; Diagnostic build.  Logs the first 256 bytes received ($0500) and up to 16
; events ($0600, 3 bytes each: code, rx count lo, rx count hi), then writes
; "zmlog" (SEQ) to device 8, drive 0 when the call ends.
;  file: "ZMLOG1", $1300-$1307 at start, rx count (2), event bytes used (1),
;        48 event bytes, 256 rx bytes
;  event codes: 00-1f header received (type), 80+t hex header sent,
;   c0+t binary header sent, e0 data subpacket ok (next entry repeats type),
;   f0 bad CRC, f1 timeout, fa C= key, fb carrier lost, fc remote CANs, ff abort
; ---------------------------------------------------------------------------
DLOG = $0500
DEV  = $0600
dgbyte: pha
        stx tmp+12
        ldx dcnt+1
        bne :+
        ldx dcnt
        sta DLOG,x
:       inc dcnt
        bne :+
        inc dcnt+1
:       ldx tmp+12
        pla
        rts
dgev:   stx tmp+12
        ldx devp
        cpx #48
        bcs :+
        sta DEV,x
        lda dcnt
        sta DEV+1,x
        lda dcnt+1
        sta DEV+2,x
        inx
        inx
        inx
        stx devp
:       ldx tmp+12
        rts
dginit: lda #0                  ; called from begin
        sta dcnt
        sta dcnt+1
        sta devp
        ldx #7
:       lda $1300,x
        sta dsnap,x
        dex
        bpl :-
        rts
dgwrite:
        lda #9
        ldx #8
        ldy #9
        jsr $ffba               ; SETLFS 9,8,9
        lda #dgnme-dgnm
        ldx #<dgnm
        ldy #>dgnm
        jsr $ffbd               ; SETNAM
        jsr $ffc0               ; OPEN
        bcs dgw9
        ldx #9
        jsr CHKOUT
        bcs dgw8
        ldx #0
:       lda dgmagic,x           ; magic, snapshot, count, devp (contiguous)
        jsr CHROUT
        inx
        cpx #dgend-dgmagic
        bne :-
        ldx #0
:       lda DEV,x
        jsr CHROUT
        inx
        cpx #48
        bne :-
        ldx #0
:       lda DLOG,x
        jsr CHROUT
        inx
        bne :-
dgw8:   jsr CLRCHN
dgw9:   lda #9
        jmp $ffc3               ; CLOSE
dgnm:   .byte "@0:ZMLOG,S,W"
dgnme:
dgmagic: .byte "ZMLOG1"
dsnap:  .res 8
dcnt:   .word 0
devp:   .byte 0
dgend:
.endif

; ---------------------------------------------------------------------------
; variables (kept across calls while the module stays loaded)
; ---------------------------------------------------------------------------
option:  .byte 1                ; bit 0 = telnet (IAC) mode, on unless f=2;
                                ; bit 1 = no size count (f=4 or 6)
good:    .byte 0,0
bad:     .byte 0,0
pos:     .byte 0,0,0,0
txon:    .byte 0                ; send session started
rxon:    .byte 0                ; receive session started
rxgot:   .byte 0                ; ZFILE received by &,16,3
txgo:    .byte 0                ; ZFILE accepted (1) / skipped (2)
single:  .byte 0
rdm:     .byte 0                ; recvdata mode: 0 plain, 1 file data
.ifdef NET
; kept from the batch header call (&,16,2) to the file call (&,16): BASIC
; reuses the input buffer ($0200, our BSS) between them
fsz:     .byte 0,0,0            ; file size; while sending from the REU,
reu:     .byte 0                ; (after fsz) $FF: file is in the REU
rpos:    .byte 0,0,0            ; (after reu) next REU offset of the file
                                ; the bytes of it not sent yet
.endif

        .segment "BSS"
.ifndef NET
fsz:     .res 3
.endif
saveflg: .res 1
savesp:  .res 1
tmo:     .res 1
tcnt:    .res 1
retry:   .res 1
cancnt:  .res 1
errrun:  .res 1
chk:     .res 1
disc:    .res 1
.ifdef LOGB
lgn:     .res 1
lgs:     .res 1
lgw:     .res 1
LG:      .res LGMAX
.endif
zfe:     .res 1
lastfe:  .res 1
eof:     .res 1
crch:    .res 1
crcl:    .res 1
crcy:    .res 1
strm:    .res 1
rscsv:   .res 1
stcnt:   .res 1
hdr:     .res 7
.ifdef NET
nh:      .res 1                 ; ZDATA header before the next subpacket
.endif
dend:    .res 2
tmp:     .res 16
