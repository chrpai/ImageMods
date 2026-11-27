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
;   $080F control (A=$FE drop DTR = hang up; A=$FD a transfer is running:
;   get reads on demand for half a second; the rest is ignored)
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
; (more code) and $1764-$177F (variables), which Image 3.0 doesn't use, and
; $9C00-$9FFF (code at $9C00 and $9F00, the 256 byte receive ring at
; $9D00, the send buffer at $9E00): the patched im keeps BASIC below $9C00, and the loader
; won't install the driver otherwise. With an REU, $8000-$FFFF of its bank
; 0 queues output the UCI can't take yet (the Zmodem module uses REU
; address 0 and 64K up).
;
; The UCI is used from the CIA2 timer A NMI (about 60 a second), and from
; the main program (NMI masked) when the send buffer fills. The NMI is
; masked while Image has the driver disabled and while a disk channel is
; current. The HyperSpeed KERNAL keeps a disk file's data waiting in the
; UCI between CHRINs; that is left alone (see uci_begin), and output waits
; in the buffer and the REU queue until the UCI is free.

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
RASTER	= $d012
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
TXBUF	= $9e00		; send buffer, 255 bytes (+ its length, for the REU)
RING_AT	= $9d00		; receive ring, 256 bytes
REUCMD	= $df01
REUREGS	= $df02		; $DF02-$DF0A: C64 address, REU address, length...
QBASE	= $80		; REU send queue: $8000-$FFFF in bank 0, 128 blocks
QMASK	= $7f
FLOW	= 30		; ticks after the last data in which get reads at once
STALE	= 30		; ticks after the last disk CHKIN before a reply
			; still waiting in the UCI counts as left over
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
	lda #STALE		; a disk file being read: its data in the UCI
	sta fresh		; is the KERNAL's for a while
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
	lda RING_AT,y
	iny
	sty TAIL
	ldy save_y
	clc
	rts
@none:	jmp get_more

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
	lda save_a
	cmp #$ff		; $FF goes out doubled
	bne :+
	jsr tx_add
:	ldx txlen		; full: send it now (or park it)
	inx
	bne @out
	jsr txroom
@out:	jsr nmi_on
	lda save_a
	ldx save_x
	ldy save_y
	rts


; queue A. When the buffer is full: send it (if the UCI is ours), else
; park it in the REU queue; else (no REU, queue full) the byte is dropped.
tx_add:
	ldx txlen
	cpx #255
	bcc @put
	pha
	jsr txroom
	pla
	ldx txlen
	cpx #255
	bcs @rts
@put:	sta TXBUF,x
	inx
	stx txlen
@rts:	rts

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
	jsr counters
	lda pend
	beq @idle
	lda UCTL		; our command still running?
	and #ST_STATE
	cmp #ST_BUSY
	beq :+
	jsr complete		; done: finish it, and go on at once
	lda pend		; (unless that started something)
	beq @idle
	rts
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
	ora qcount
	beq :+
	jmp flush
:	lda gap			; after an empty read, wait a little
	beq :+
	dec gap
@rts:	rts
:
; start a READ for what fits in the ring (also from get_more)
rd_start:
	lda TAIL		; room in the ring: tail - head - 1
	clc
	sbc HEAD
	cmp #16
	bcc rd_rts		; (almost) full: TCP holds the relay back
	pha
	lda #N_READ
	jsr uci_cmd
	pla
	bcs rd_rts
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
rd_rts:	rts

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
	lda pend
	cmp #4
	bne @rd
	lda #0			; 4: WRITE. Only its status
	sta pend
	jsr uci_finish
	bne @bad
	rts
@bad:	jmp bad_stat
@rd:	lsr pend		; 1: READ, 2: OPEN_TCP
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
	jsr gotdata		; not empty: read again at once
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
	sta qcount
	sta qhead
	sta qtail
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
pend:	.res 1		; 1 READ, 2 OPEN_TCP, 4 WRITE running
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
txlen:	.res 1		; bytes in TXBUF
save_a:	.res 1
save_x:	.res 1
save_y:	.res 1
stat:	.res 2		; status: the first two characters
bad:	.res 2		; the last bad status (for a memory dump)
nbad:	.res 1		; bad statuses so far
errs:	.res 1		; bad statuses in a row
tail:	.res 2		; status: the last two characters
hook_y:	.res 1		; Y across CHKIN / CHKOUT
rline:	.res 1		; raster line last seen (wait timing)
vars_end:

.segment "BUF"
qcount:	.res 1		; blocks in the REU queue
qhead:	.res 1
qtail:	.res 1
fresh:	.res 1		; ticks left in which UCI data is the KERNAL's
flow:	.res 1		; ticks left in which data counts as flowing
reu:	.res 1		; $80: REU present
rsave:	.res 9		; the REU registers, kept across our transfers

;======================================================================
; $CF00: more code, then the receive ring ($CFE0, 32 bytes)

.segment "HIGH"

; get the UCI ready for a command and send the target byte
; C=1: the UCI is somebody else's, try later.
; A reply waiting that isn't ours is the HyperSpeed KERNAL's: the rest of a
; disk file it reads with CHRIN, across CLRCHN and the next CHKIN. Taking it
; would end the file early (a menu would stop), so it is left alone while
; the file is being read. Only when it is still there STALE ticks after the
; last CHKIN does the NMI end it (the KERNAL would otherwise end it at its
; next disk command; the Ultimate keeps the file position).
uci_begin:
	lda UCTL
	and #ST_ERR
	beq :+
	lda #CLRERR
	sta UCTL
:	bit $029e		; the KERNAL is building a command
	bmi @later
@st:	lda UCTL
	and #ST_STATE
	beq @go
	cmp #ST_BUSY
	beq @busy
	lda innmi		; somebody's reply: left over?
	beq @later
	lda fresh
	bne @later
	lda #ACC		; yes: acknowledge until the UCI is idle
	sta UCTL
	bne @st
@go:	lda #NET
	sta UCMD
	clc
	rts
@busy:	lda innmi		; in the NMI: maybe the KERNAL's own command,
	bne @later		; which can't finish while we wait; try later
	jsr uci_wait		; else ours: wait
	jmp @st
@later:	sec
	rts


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


; next reply byte? C=1: none. Waits a moment, as the flag can drop while
; the Ultimate is still filling the reply.
col_wait:
	ldy #45			; ~3 ms
:	bit UCTL
	bmi @yes
	jsr line
	bne :-
	sec
	rts
@yes:	clc
	rts

; Waits are timed by the VIC's raster line, not by loop passes: Zmodem and
; others switch the C64U's turbo on, and a loop count then lasts only a
; fraction of the time. Y-1 and Z=1 at 0 if a line has passed; else Z=0.
line:	lda RASTER
	cmp rline
	beq @no
	sta rline
	dey
	rts
@no:	lda #1
	rts

; A into the receive ring (dropped if full)
ring_put:
	ldy HEAD
	sta RING_AT,y
	iny
	cpy TAIL
	beq :+
	sty HEAD
:	rts

; wait for a running command of ours and finish it (NMI masked)
settle:
	lda pend
	beq @rts
	jsr uci_wait
	jmp complete
@rts:	rts

; wait while busy, at most ~1 s; then abort
uci_wait:
	ldx #60			; 60 x 256 lines
	ldy #0
:	lda UCTL
	and #ST_STATE
	cmp #ST_BUSY
	bne idle_rts
	jsr line
	bne :-
	dex
	bne :-
	lda #ABRT
	sta UCTL
uci_idle:
	ldy #50			; ~3 ms
:	lda UCTL
	and #ST_STATE|ACC
	beq idle_rts
	jsr line
	bne :-
idle_rts:
	rts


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
	lda #$55		; REU there? (its registers keep what is
	sta REUREGS		; written; nothing at $DF02 otherwise)
	lda #$aa
	sta REUREGS+1
	cmp REUREGS+1
	bne :+
	lda REUREGS
	cmp #$55
	bne :+
	lda #$80
	sta reu
:	lda #$7f
	sta ICR2		; no CIA2 NMIs but ours
	lda #<LATCH
	sta TA2LO
	lda #>LATCH
	sta TA2HI
	lda #$11		; start, continuous, load the latch
	sta CRA2
	jmp enable

;======================================================================
; $9C00: more code. im (patched) keeps BASIC below $9C00; the loader
; checks that before it installs the driver.

.segment "XCODE"

; make room in a full send buffer: send it, else park it in the REU
txroom:
	jsr settle
	jsr flush
	lda DFLTI		; a disk file is current: the KERNAL's next read
	cmp #4			; must not meet our WRITE (SoftIEC would end
	bcs :+			; the file early), so wait for it here
	lda DFLTO
	cmp #4
	bcc :++
:	jsr settle
:	lda txlen
	beq @rts
	bit reu
	bpl @rts		; no REU: the caller drops the byte
	lda qcount
	bmi @rts		; queue full (128): dropped
	jsr stash
@rts:	rts

; send the REU queue's oldest block, else the buffer, in one WRITE
flush:
	lda txlen
	ora qcount
	beq @rts
	lda #N_WRITE
	jsr uci_cmd
	bcs @rts
	lda qcount
	beq @send
	lda txlen		; the buffer is newer: park it behind
	beq :+
	jsr stash
:	ldx qhead		; the oldest block into the buffer
	lda #$91		; fetch, now
	jsr reu_dma
	lda TXBUF+255
	sta txlen
	inc qhead
	dec qcount
@send:	ldx #0
	cpx txlen
	beq @ex
:	lda TXBUF,x
	sta UCMD
	inx
	cpx txlen
	bne :-
@ex:	lda #0
	sta txlen
	lda #4			; the WRITE runs on while we fill the buffer
	jmp start		; again; settle / the NMI finish it
@rts:	rts

; the buffer (and its length) to the queue's next block
stash:
	lda txlen
	sta TXBUF+255
	ldx qtail
	lda #$90		; stash, now
	jsr reu_dma
	inc qtail
	inc qcount
	lda #0
	sta txlen
	rts

; A = REU command, X = block: TXBUF page <-> REU $8000 + X*256 (bank 0).
; The REU registers are kept: the Zmodem module may be setting them up for
; its own transfer when the NMI comes.
reu_dma:
	pha
	ldy #8
:	lda REUREGS,y
	sta rsave,y
	dey
	bpl :-
	lda #<TXBUF
	sta REUREGS		; C64 address
	lda #>TXBUF
	sta REUREGS+1
	lda #0
	sta REUREGS+2		; REU address
	sta REUREGS+4		; bank 0
	sta REUREGS+5		; length $0100
	sta REUREGS+8		; both addresses count up
	txa
	and #QMASK
	ora #QBASE
	sta REUREGS+3
	lda #1
	sta REUREGS+6
	pla
	sta REUCMD
	ldy #8
:	lda rsave,y
	sta REUREGS,y
	dey
	bpl :-
	rts


;======================================================================
; $9F00: more code (copied by the loader too)

.segment "XCODE2"

; get found the ring empty. While data is flowing (some came in during the
; last half second), read again right now instead of waiting for the next tick:
; a transfer then goes as fast as the UCI answers, not 60 reads a second.
; Not while the driver is off or a disk channel is current, nor when the
; line is quiet (an idle BBS polls get all the time).
get_more:
	lda state
	cmp #S_LINK
	bne @none
	lda flow
	beq @none		; quiet
	lda off
	bmi @none		; off
	lda DFLTI
	cmp #4
	bcs @none
	lda DFLTO
	cmp #4
	bcs @none
	stx save_x
	jsr nmi_off
	jsr settle		; finish ours (a READ there fills the ring)
	lda txlen		; output waiting: send it now. A protocol that
	beq :+			; polls is waiting for the answer to it (a
	jsr flush		; handshake code, a short block), so it
	jsr settle		; shouldn't wait for the tick
:	ldy TAIL
	cpy HEAD
	bne :+
	jsr rd_start		; still empty: read now
	jsr settle
:	jsr nmi_on
	ldx save_x
	ldy TAIL
	cpy HEAD
	beq @none
	lda RING_AT,y
	iny
	sty TAIL
	ldy save_y
	clc
	rts
@none:	ldy save_y
	sec
	rts

; a READ brought data (cnt bytes): read again at once. A stream (32 bytes
; or more at once: an upload) counts as flowing, so get reads on its own;
; keys typed don't, or every character Image prints would wait for a READ
; (Image looks for a key after each one).
gotdata:
	lda #0
	sta gap
	lda cnt
	cmp #32
	bcc :+
	lda #FLOW
	sta flow
:	rts

; per tick: count down fresh (disk data) and flow (data coming in)
counters:
	ldx #1
:	lda fresh,x
	beq :+
	dec fresh,x
:	dex
	bpl :--
	rts

; control: A = $FE drops DTR: the relay hangs up. A = $FD: a protocol is
; waiting for data (patched Punter calls it with every poll): get reads at
; once for the next half second, as while a stream comes in, so short
; handshake codes don't wait for the tick. The rest is ignored.
control:
	cmp #$fe
	bne :+
	inc dtr
:	cmp #$fd
	bne :+
	lda #FLOW
	sta flow
:	rts
