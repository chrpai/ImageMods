; Image BBS 3.0 RS232 driver: Ultimate Net
;
; Talks TCP through the network target of the Ultimate Command Interface
; (UCI) of a C64 Ultimate / Ultimate 64 / Ultimate-II+, instead of an ACIA.
; The UCI can't accept connections, so the driver dials out to a telnet
; relay (github.com/chrpai/relay), which plays the modem: it answers Image's
; AT commands, rings when a caller arrives, and dials out for ATD.
;
; Link to the relay: bytes both ways, $FF doubled. Escapes:
;   relay -> C64: $FF $01 carrier on, $FF $00 carrier off
;   C64 -> relay: $FF $02 hello (sent first), $FF $00 DTR dropped
;
; Same entry points, KERNAL hooks, receive ring indices and carrier flag as
; Image's own SwiftLink driver, so ml 3.0 and the protocols work unchanged:
;   $0800 init, $0803 enable, $0806 disable, $0809 get, $080C put,
;   $080F control (A=$FE drop DTR = hang up; the rest is ignored)
;   ring indices: $029B head (written here), $029C tail (moved by get)
;   carrier: $D009 = $10 carrier, $00 no carrier, as Image's SwiftLink driver
;   sets it (ml 3.0 turns $10 into bit 7 of $07F1, online)
;
; Relay address: BASIC pokes it into the config block at $0814 (port low,
; port high, request flag, then the host name ending in 0; $0812 holds "UN"
; to tell this driver from the others) and then sets the request flag to 1;
; the driver (re)connects. Until the relay answers, every
; command line Image sends gets 0 (OK) back from here, so Image's modem
; setup goes through.
;
; Memory: $0800-$0BFF (Image's RS232 driver and buffer pages), $CF00-$CFFF
; (more code and the 32 byte receive ring) and $1764-$177F (variables);
; Image 3.0 uses neither of the last two.
;
; The UCI is used from the CIA2 timer A NMI (about 60 a second). That NMI is
; masked while Image has the driver disabled and while a disk channel is
; open, so it never runs into the KERNAL's own UCI traffic (SoftIEC with the
; HyperSpeed KERNAL). The main program touches the UCI only with it masked.

.setcpu "6502"

UCTL	= $df1c		; write: control, read: status
UCMD	= $df1d
URESP	= $df1e
USTAT	= $df1f
PUSH	= $01
ACC	= $02
ABRT	= $04
CLRERR	= $08
ST_STATE = $30
ST_BUSY	= $10
ST_ERR	= $08

NET	= $03		; network target
N_OPEN	= $07
N_CLOSE	= $09
N_READ	= $10
N_WRITE	= $11

HEAD	= $029b
TAIL	= $029c
CARRIER	= $d009
ICR2	= $dd0d
TA2LO	= $dd04
TA2HI	= $dd05
CRA2	= $dd0e
KNMI	= $fe56		; KERNAL NMI, after the registers are pushed
FINDFN	= $f30f		; KERNAL: find logical file X
SETFN	= $f31f		; KERNAL: set up file parameters
NOTOPEN	= $f701		; KERNAL: "file not open"
DFLTI	= $99
DFLTO	= $9a
FA	= $ba

LATCH	= 16421		; ~60 ticks a second on PAL, ~62 on NTSC
TXMAX	= 24
HOSTMAX	= 30

; states
S_NONE	= 0		; no relay address yet
S_RETRY	= 1		; wait, then dial the relay
S_OPEN	= 2		; OPEN_TCP running
S_LINK	= 3		; on the relay

CR	= $0d

.segment "DRV"

	jmp init
	jmp enable
	jmp disable
	jmp get
	jmp put
	jmp control

; $0812: "UN" (this driver), then the config block, set by BASIC
	.byte "UN"
rport:	.word 6400	; relay port
req:	.byte 0		; 1: (re)connect to the relay
host:	.res HOSTMAX	; relay host name, 0 at the end

; KERNAL vectors (page 3 offset) and our handlers. init swaps each address
; with the vector and puts a JMP in front: the entries become JMP (old).
hooks:
	.byte $18
	.word nmi
	.byte $1a
v_open:	.word h_open
	.byte $1c
v_close: .word h_close
	.byte $1e
v_chkin: .word h_chkin
	.byte $20
v_ckout: .word h_ckout
	.byte $22
v_clrch: .word h_clrch
	.byte $2a
v_getin: .word h_getin
	.byte $30
v_load:	.word h_load
	.byte $32
v_save:	.word h_save
	.byte 0

old_open  = v_open-1
old_close = v_close-1
old_chkin = v_chkin-1
old_ckout = v_ckout-1
old_clrch = v_clrch-1
old_getin = v_getin-1
old_load  = v_load-1
old_save  = v_save-1


;======================================================================
; enable / disable: Image calls these around disk access and more

enable:
	php
	pha
	lda #0
	sta off
	jsr nmi_on
	pla
	plp
	rts

disable:
	php
	pha
	lda #$80
	sta off
	jsr nmi_off
	txa
	pha
	tya
	pha
	jsr settle		; finish a read that is running
	pla
	tay
	pla
	tax
	pla
	plp
	rts

nmi_off:
	lda #$01
	sta ICR2
	rts

; timer NMI on, unless disabled or a disk channel is the current input or
; output (read from the KERNAL itself, so it can't go stale)
nmi_on:
	lda off
	bmi :+
	lda DFLTI
	cmp #4
	bcs :+
	lda DFLTO
	cmp #4
	bcs :+
	lda #$81
	sta ICR2
:	rts

;======================================================================
; KERNAL hooks: other devices run with our NMI masked

h_open:	jsr disable
	jsr old_open
	jmp enable
h_close: jsr disable
	jsr old_close
	jmp enable
h_load:	jsr disable
	jsr old_load
	jmp enable
h_save:	jsr disable
	jsr old_save
	jmp enable
h_clrch: jsr disable
	jsr old_clrch
	jmp enable

; CHKIN / CHKOUT: device 2 is ours. While a disk channel is the current
; input or output our NMI stays masked, so nothing of ours runs between its
; CHRINs; switching to any other device (or CLRCHN) unmasks it.
h_chkin: sty hook_y		; the KERNAL keeps Y; callers count with it
	ldy #DFLTI
	bne :+
h_ckout: sty hook_y
	ldy #DFLTO
:	stx save_x
	jsr FINDFN
	beq :+
	ldy hook_y
	jmp NOTOPEN
:	jsr SETFN
	ldx save_x
	lda FA
	cmp #2
	bne @other
	sta $0000,y		; current input or output device = 2
	ldy hook_y
	clc
	jmp enable
@other:	jsr disable
	cpy #DFLTI
	bne :+
	jsr old_chkin
	jmp @done
:	jsr old_ckout
@done:	ldy hook_y
	jmp enable

; GETIN from device 2 reads the ring (A=0 if empty)
h_getin: lda DFLTI
	cmp #2
	beq :+
	jmp old_getin
:	jsr get
	bcc :+
	lda #0
:	clc
	rts

;======================================================================
; get: C=0 and A = byte, or C=1 if none. Keeps X and Y.

get:
	sty save_y
	ldy TAIL
	cpy HEAD
	beq @none
	lda ring,y
	iny
	cpy #32
	bcc :+
	ldy #0
:	sty TAIL
	ldy save_y
	clc
	rts
@none:	ldy save_y
	sec
	rts

;======================================================================
; put: A = byte. Keeps A, X and Y.

put:
	sta save_a
	stx save_x
	sty save_y
	jsr nmi_off
	lda state
	cmp #S_LINK
	beq @link
	lda save_a		; not on the relay: OK to every line
	cmp #CR
	bne @out
	lda #'0'
	jsr ring_put
	lda #CR
	jsr ring_put
	jmp @out
@link:	lda save_a
	jsr tx_add
	cmp #$ff		; $FF goes out doubled
	bne @out
	jsr tx_add
@out:	jsr nmi_on
	lda save_a
	ldx save_x
	ldy save_y
	rts

;======================================================================
; control: A = $FE drops DTR: the relay hangs up. The rest is ignored.

control:
	cmp #$fe
	bne :+
	inc dtr
:	rts

;======================================================================
; NMI

nmi:
	pha
	txa
	pha
	tya
	pha
	lda ICR2
	bpl @key		; not the CIA2: the RESTORE key
	lda innmi
	bne @out		; the last tick is still running
	inc innmi
	jsr tick
	dec innmi
@out:	pla
	tay
	pla
	tax
	pla
	rti
@key:	ldy #0
	jmp KNMI

; one step of the link, at most one new UCI command
tick:
	lda pend
	beq @idle
	lda UCTL		; our command still running?
	and #ST_STATE
	cmp #ST_BUSY
	beq :+
	jmp complete
:	inc age
	bne @rts
	dec age_hi		; ~17 seconds: give up
	bne @rts
	lda #ABRT
	sta UCTL
	jsr uci_idle
	lda #0
	sta pend
	jmp lost
@idle:	lda req
	beq :+
	lda #0
	sta req
	jsr close
	lda #10
	jmp retry_in
:	ldx state
	dex			; S_RETRY
	bne :+
	dec retry
	bne @rts
	jmp open_relay
:	cpx #S_LINK-1
	bne @rts
	lda dtr			; DTR dropped: tell the relay
	beq :+
	lda #0
	sta dtr
	lda #$ff
	jsr tx_add
	lda #$00
	jsr tx_add
:	lda txlen
	beq :+
	jmp flush
:	lda gap			; after an empty read, wait a little
	beq :+
	dec gap
@rts:	rts
:	lda TAIL		; room in the ring: tail - head - 1
	clc
	sbc HEAD
	and #$1f
	cmp #8
	bcc @rts		; (almost) full: TCP holds the relay back
	pha
	lda #N_READ
	jsr uci_cmd
	pla
	bcs @rts
	sta UCMD
	lda #0
	sta UCMD
	lda #1			; a READ is running
start:	sta pend
	lda #PUSH
	sta UCTL
	lda #0
	sta age
	lda #4
	sta age_hi
	rts

; the link is gone (or a command of ours hung)
lost:
	jsr close
	lda #60			; back on the relay in a second
retry_in:
	sta retry
	lda #S_RETRY
	ldx host
	bne :+
	lda #S_NONE		; no relay address
:	sta state
	rts

; our command finished
complete:
	lsr pend		; 1: READ, 2: OPEN_TCP
	bcs collect
	lda #0
	sta pend
	; OPEN_TCP: the reply is the socket number
	jsr col_wait
	bcs @fail
	lda URESP
	sta sock
	jsr uci_finish
	bne @fail
	lda #S_LINK
	sta state
	lda #0
	sta esc
	sta errs
	lda #$ff		; hello
	jsr tx_add
	lda #$02
	jmp tx_add
@fail:	jsr uci_finish
	lda #240		; try again in 4 s
	bne retry_in

; READ finished: 2 byte count, then the data
collect:
	lda #4			; an empty read: wait before the next one
	sta gap
	jsr col_wait
	bcs @stat
	lda URESP
	sta cnt
	jsr col_wait
	bcs @stat
	lda URESP
	bne @stat		; $FFFF: no data
	lda cnt
	beq @stat
	lda #0			; not empty: read again at once
	sta gap
@byte:	jsr col_wait
	bcs @stat
	lda URESP
	ldx esc
	bne @esc
	cmp #$ff
	bne @data
	inc esc
	bne @next
@esc:	dec esc
	cmp #$ff
	beq @data
	cmp #2
	bcs @next		; unknown: ignore
	asl			; 1: carrier on -> $10, 0: off -> $00
	asl
	asl
	asl
	sta CARRIER
	jmp @next
@data:	jsr ring_put
@next:	dec cnt
	bne @byte
@stat:	jsr uci_finish
	beq @ok			; 00,OK
	lda stat		; 02,NO DATA is just no data
	cmp #'0'
	bne @bad
	lda stat+1
	cmp #'2'
	bne @bad
	; "02,NO DATA: 11" (EAGAIN) is just no data. Another errno, such as
	; 104 (connection reset, when the relay restarts), means the socket is
	; dead; without this the driver would sit on it for good.
	lda tail+1
	cmp #'0'
	bcc @ok			; not a number: no errno given
	cmp #'9'+1
	bcs @ok
	cmp #'1'
	bne @bad
	lda tail
	cmp #'1'
	beq @ok
@bad:	jmp bad_stat
@ok:	lda #0
	sta errs
	rts

; close the socket (if there is one) and drop carrier
close:
	lda #0
	sta CARRIER
	sta txlen
	lda state
	cmp #S_LINK
	bne @rts		; no socket
	lda #N_CLOSE
	jsr uci_cmd
	bcs @rts
	jsr uci_exec
@rts:	lda #S_RETRY
	sta state
	rts

;======================================================================
; UCI

; start command A on our socket: target, command, socket. C=1: busy.
uci_cmd:
	pha
	jsr uci_begin
	pla
	bcs @rts
	sta UCMD
	lda sock
	sta UCMD
@rts:	rts

; get the UCI ready for a command and send the target byte
; C=1: busy with a command of somebody else, try later.
; A reply nobody took (the prefetch the HyperSpeed KERNAL keeps open after
; a CHKIN) is ended first; the Ultimate keeps the file position.
uci_begin:
	lda UCTL
	and #ST_ERR
	beq :+
	lda #CLRERR
	sta UCTL
:	lda UCTL
	and #ST_STATE
	beq @go
	cmp #ST_BUSY
	beq @busy
	lda #ACC
	sta UCTL
	jsr uci_idle
@go:	lda #NET
	sta UCMD
	clc
	rts
@busy:	sec
	rts

; push, wait, finish. Z=1: 00,OK
uci_exec:
	lda #PUSH
	sta UCTL
	jsr uci_wait
; drop the rest of the reply, read the status, acknowledge. Z=1: 00,OK
uci_finish:
:	jsr col_wait
	bcs :+
	lda URESP
	jmp :-
:	ldx #0
	stx stat
	stx stat+1
@st:	bit UCTL
	bvc @ack
	lda USTAT
	ldy tail+1		; the last two characters, for the errno
	sty tail
	sta tail+1
	cpx #2
	bcs :+
	sta stat,x		; the first two characters
:	inx
	bne @st
@ack:	lda #ACC
	sta UCTL
	jsr uci_idle
	lda stat
	cmp #'0'
	bne :+
	lda stat+1
	cmp #'0'
:	rts

.segment "VARS"		; $1764-$177F, unused by Image 3.0
vars:
state:	.res 1
pend:	.res 1		; 1 READ, 2 OPEN_TCP running
off:	.res 1		; bit 7: disabled
dtr:	.res 1		; DTR dropped, not told yet
innmi:	.res 1
sock:	.res 1
retry:	.res 1
gap:	.res 1
age:	.res 1
age_hi:	.res 1
cnt:	.res 1
esc:	.res 1
txlen:	.res 1
save_a:	.res 1
save_x:	.res 1
save_y:	.res 1
stat:	.res 2		; status: the first two characters
bad:	.res 2		; the last bad status (for a memory dump)
nbad:	.res 1		; bad statuses so far
errs:	.res 1		; bad statuses in a row
tail:	.res 2		; status: the last two characters
hook_y:	.res 1		; Y across CHKIN / CHKOUT
vars_end:

.segment "BUF"
txbuf:	.res TXMAX

;======================================================================
; $CF00: more code, then the receive ring ($CFE0, 32 bytes)

.segment "HIGH"

; a READ or WRITE of ours came back with an error. The Ultimate can fumble
; one while SoftIEC is busy with the disk; the socket is still fine. Only
; eight in a row mean the link is gone.
bad_stat:
	lda stat
	sta bad
	lda stat+1
	sta bad+1
	inc nbad
	inc errs
	lda errs
	cmp #8
	bcc :+
	jmp lost		; (errs is cleared on the next connect)
:	rts

open_relay:
	jsr uci_begin
	bcs @later
	lda #N_OPEN
	sta UCMD
	lda rport
	sta UCMD
	lda rport+1
	sta UCMD
	ldx #0
:	lda host,x
	sta UCMD
	beq :+
	inx
	bne :-
:	lda #S_OPEN
	sta state
	lda #2			; an OPEN_TCP is running
	jmp start
@later:	lda #2
	jmp retry_in

; queue A; send the queue when it is full (UCI ours: NMI masked, or in it)
tx_add:
	ldx txlen
	sta txbuf,x
	inx
	stx txlen
	cpx #TXMAX
	bcc :+
	pha
	jsr settle
	jsr flush
	pla
:	rts

; next reply byte? C=1: none. Waits a moment, as the flag can drop while
; the Ultimate is still filling the reply.
col_wait:
	ldy #0
:	bit UCTL
	bmi @yes
	dey
	bne :-
	sec
	rts
@yes:	clc
	rts

; A into the receive ring (dropped if full)
ring_put:
	ldy HEAD
	sta ring,y
	iny
	cpy #32
	bcc :+
	ldy #0
:	cpy TAIL
	beq :+
	sty HEAD
:	rts

; send the transmit queue
flush:
	lda #N_WRITE
	jsr uci_cmd
	bcs @rts
	ldx #0
:	lda txbuf,x
	sta UCMD
	inx
	cpx txlen
	bne :-
	lda #0
	sta txlen
	jsr uci_exec
	beq @rts
	jmp bad_stat
@rts:	rts

; wait for a running command of ours and finish it (NMI masked)
settle:
	lda pend
	beq @rts
	jsr uci_wait
	jmp complete
@rts:	rts

; wait while busy, at most ~1 s; then abort
uci_wait:
	ldx #0
:	lda UCTL
	and #ST_STATE
	cmp #ST_BUSY
	bne idle_rts
	dey
	bne :-
	dex
	bne :-
	lda #ABRT
	sta UCTL
uci_idle:
	ldy #0
:	lda UCTL
	and #ST_STATE|ACC
	beq idle_rts
	dey
	bne :-
idle_rts:
	rts

.segment "RING"
ring:	.res 32

;======================================================================
; init runs once, at boot: the loader copies it to $CA00 (Image's protocol
; area, free until a protocol module loads) and jumps here, so it takes no
; room in the driver. Image never calls $0800 itself.

.segment "INIT"

init:
	ldx #0
	lda #$03
	sta $15
@hk:	lda hooks,x
	beq @done
	sta $14
	lda #$4c		; JMP
	sta hooks,x
	inx
	ldy #0
@sw:	lda hooks,x
	pha
	lda ($14),y
	sta hooks,x
	pla
	sta ($14),y
	iny
	inx
	cpy #2
	bcc @sw
	bcs @hk
@done:	lda #0			; clear our variables
	ldx #vars_end-vars-1
:	sta vars,x
	dex
	bpl :-
	sta HEAD
	sta TAIL
	sta CARRIER		; no carrier ($00)
	lda #$7f
	sta ICR2		; no CIA2 NMIs but ours
	lda #<LATCH
	sta TA2LO
	lda #>LATCH
	sta TA2HI
	lda #$11		; start, continuous, load the latch
	sta CRA2
	jmp enable

