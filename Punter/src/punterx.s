; Additions to Image BBS 3.0's "++ punter" (2408 bytes, $C000-$C967), for
; the Ultimate Net driver. tools/patch_punter.py appends this at $C968 and
; points three places of the module here; the protocol itself is Image's,
; unchanged.
;
; 1. Downloads read the whole file into the REU first ($C034 -> pscan),
;    and the block reader ($C4E3) takes its bytes from there (rchkin,
;    rchrin, rreadst). With the HyperSpeed KERNAL, reading a block from
;    disk leaves the rest of the file waiting in the UCI, and the network
;    driver can't send until that clears: up to half a second per block.
;    Without an REU (or if the file wraps over it), the disk is read as
;    before.
; 2. The input poll ($C30F) asks the driver for a byte (and, with the
;    Ultimate Net driver, tells it a transfer is waiting: control $FD), so
;    a handshake code is read as soon as it arrives instead of on the
;    driver's next tick. With another driver it does what it did.

.setcpu "6502"

LC785	= $c785		; Punter: transfer setup (saves the stack for aborts)
LC1C4	= $c1c4		; Punter: finish (results to BASIC)
LC7E6	= $c7e6		; Punter: &,4 (get a modem byte)
CHKIN	= $ffc6
CHRIN	= $ffcf
READST	= $ffb7
CLRCHN	= $ffcc
REUCMD	= $df01
REUC64	= $df02
REUADR	= $df04
REULEN	= $df07
REUCTL	= $df0a
STASH	= $90
FETCH	= $91
PAGE	= $0500		; staging page for the scan (Punter's buffers are
			; free before the transfer starts)
DRVID	= $0812		; "UN": the Ultimate Net driver
DRVON	= $0803
DRVGET	= $0809
DRVCTL	= $080f
HEAD	= $029b
TAIL	= $029c

.segment "CODE"

;----------------------------------------------------------------------
; $C034: in place of JSR $C785 before a download. The file (logical file
; 2) is open at its start.
pscan:	lda #0
	sta cache
	lda #$55		; REU there? (its registers keep what is
	sta REUC64		; written; nothing at $DF02 otherwise)
	lda #$aa
	sta REUC64+1
	cmp REUC64+1
	bne @disk
	lda #0
	sta rpos
	sta rpos+1
	sta rpos+2
	sta REUCTL
	lda mark		; marker at REU 0: a file too big for the REU
	sta one			; wraps over it
	lda #STASH
	jsr dma0
	ldx #2
	jsr CHKIN
	bcs @disk
@page:	ldy #0
@byte:	jsr CHRIN
	sta PAGE,y
	iny
	jsr READST
	bne @last
	tya
	bne @byte
	jsr stash		; Y = 0: a full page
	jmp @page
@last:	and #$ff-$40		; anything but EOI: a read error
	bne @fail
	jsr stash
	jsr CLRCHN
	lda #FETCH		; marker still there?
	jsr dma0
	lda one
	cmp mark
	bne @fail2
	ldx #2			; size = rpos, read from the start again
:	lda rpos,x
	sta fsz,x
	lda #0
	sta rpos,x
	dex
	bpl :-
	lda #<one		; from now on every transfer is one byte to
	sta REUC64		; "one", with the C64 address fixed: rchrin
	lda #>one		; only sets the REU address
	sta REUC64+1
	lda #$80
	sta REUCTL
	lda #1			; (the length stays 1)
	sta REULEN
	lsr
	sta REULEN+1
	dec cache		; $FF: read from the REU
@disk:	jmp LC785
@fail:	jsr CLRCHN
@fail2:	pla			; the file can't be sent: end the transfer
	pla			; with nothing sent (back to BASIC from the
	jsr LC785		; module's call)
	jmp LC1C4

; PAGE (Y bytes, Y = 0: 256) to the REU at 64K + rpos; rpos += that
stash:	lda #<PAGE
	sta REUC64
	lda #>PAGE
	sta REUC64+1
	lda #0
	sta REULEN+1
	sty REULEN
	tya
	bne :+
	inc REULEN+1		; 256
:	jsr radr
	lda #STASH
	sta REUCMD
	tya
	beq :+
	sty rpos		; the last, short page (rpos was a page start)
	rts
:	inc rpos+1		; +256
	bne :+
	inc rpos+2
:	rts

; REU address = 64K + rpos
radr:	lda rpos
	sta REUADR
	lda rpos+1
	sta REUADR+1
	lda rpos+2
	clc
	adc #1
	sta REUADR+2
	rts

; "one" <-> REU address 0, command A
dma0:	ldx #<one
	stx REUC64
	ldx #>one
	stx REUC64+1
	ldx #0
	stx REUADR
	stx REUADR+1
	stx REUADR+2
	stx REULEN+1
	inx
	stx REULEN
	sta REUCMD
	rts

;----------------------------------------------------------------------
; $C4E3: the block reader's CHKIN / CHRIN / READST
rchkin:	bit cache
	bmi :+
	jmp CHKIN
:	clc
	rts

rchrin:	bit cache
	bmi :+
	jmp CHRIN
:	jsr radr
	lda #FETCH
	sta REUCMD
	inc rpos
	bne :+
	inc rpos+1
	bne :+
	inc rpos+2
:	lda one
	clc
	rts

; EOI ($40) once the last byte has been read
rreadst: bit cache
	bmi :+
	jmp READST
:	lda rpos+2
	cmp fsz+2
	bne :+
	lda rpos+1
	cmp fsz+1
	bne :+
	lda rpos
	cmp fsz
:	lda #0
	bcc :+
	lda #$40
:	ora #0
	rts

;----------------------------------------------------------------------
; $C30F: a byte from the modem? C=0 and A = byte, C=1 none. Keeps X, Y.
pget:	lda DRVID
	cmp #'U'
	bne @old
	lda DRVID+1
	cmp #'N'
	bne @old
	lda #$fd		; Ultimate Net: a transfer is waiting
	jsr DRVCTL
	jsr DRVON		; (what &,4 does first)
	sec
	jmp DRVGET		; C=0: byte in A (keeps X, Y)
@old:	lda HEAD		; another driver: as Image's Punter did
	cmp TAIL
	beq @none
	tya
	pha
	txa
	pha
	jsr LC7E6
	sta one
	pla
	tax
	pla
	tay
	lda one
	clc
	rts
@none:	sec
	rts

;----------------------------------------------------------------------
cache:	.byte 0			; $FF: the file is in the REU
rpos:	.byte 0,0,0		; next byte (REU offset from 64K)
fsz:	.byte 0,0,0		; the file's size
one:	.byte 0
mark:	.byte $a5
