; AutoBoot: the C64 boots straight into Image BBS.
;
; Goes into the free space ($FB18-$FC56, filled with $33) of the HyperSpeed
; KERNAL u64hskernal931v4.bin; the end of its reset routine ($FCFF, stock
; JMP ($A000)) jumps here instead of to BASIC. tools/patch_autoboot.py
; applies it.
;
; After the usual BASIC init it shows a countdown: RETURN boots Image at
; once, any other key goes to BASIC (with the usual banner), and when the
; countdown runs out Image boots. Booting means a loader copied to $02A7
; loads "IMAGE 3.0" from device 8 (as LOAD"IMAGE 3.0",8,1 would) and RUNs
; it, as if typed.

.setcpu "6502"

CHROUT	= $ffd2
GETIN	= $ffe4
SETMSG	= $ff90
SETNAM	= $ffbd
LOAD	= $ffd5
INITV	= $e453		; BASIC: vectors
INITBA	= $e3bf		; BASIC: RAM, pointers
COLD	= $e394		; BASIC cold start (banner, READY.)
PRINT	= $e716		; screen editor: print A
LINKPRG	= $a533		; BASIC: relink lines
CLRVAR	= $a871		; BASIC: CLR (as RUN does)
NEWSTT	= $a7ae		; BASIC: run the next statement
JIFFY	= $a2		; jiffy clock, low byte
PALNTSC	= $02a6		; 1 = PAL
STUB	= $02a7		; where the loader runs
SECONDS	= 10		; countdown
DEVICE	= 8

secs	= $fe		; seconds left
ticks	= $fc		; jiffies left in this second
last	= $fd		; jiffy clock last seen

.segment "CODE"

boot:	jsr INITV
	jsr INITBA
	ldx #$fb
	txs
	ldx #0
:	lda message,x
	beq :+
	jsr CHROUT
	inx
	bne :-
:	lda #SECONDS
	sta secs
count:	lda secs		; "10", " 9" ... (then two cursor lefts)
	ldx #' '
	cmp #10
	bcc :+
	ldx #'1'
	sbc #10
:	pha
	txa
	jsr CHROUT
	pla
	clc
	adc #'0'
	jsr CHROUT
	lda #$9d		; cursor left
	jsr CHROUT
	lda #$9d
	jsr CHROUT
	jsr second
	bcs basic		; another key
	dec secs
	bne count
image:	ldx #stub_end-stub_load-1
:	lda stub_load,x
	sta STUB,x
	dex
	bpl :-
	lda #DEVICE
	sta $ba
	jmp STUB
basic:	jmp COLD

; wait a second (60 or 50 jiffies). C=0: time's up; C=1: a key other than
; RETURN; RETURN boots at once
second:	lda #60
	ldx PALNTSC
	beq :+
	lda #50
:	sta ticks
	lda JIFFY
	sta last
@wait:	jsr GETIN
	bne @key
	lda JIFFY
	cmp last
	beq @wait
	sta last
	dec ticks
	bne @wait
	clc
	rts
@key:	cmp #13
	beq :+
	sec
	rts
:	pla			; RETURN: drop the return address, boot now
	pla
	jmp image

message:
	.byte $93, "IMAGE BBS AUTOSTART", 13, 13
	.byte "PRESS RETURN TO BOOT NOW", 13
	.byte "PRESS ANY OTHER KEY FOR BASIC", 13, 13
	.byte "STARTING IN ", 0

; the loader, copied to $02A7 and run there. It ends on $0300-$0303, the
; IERROR and IMAIN vectors: IMAIN points at the loader while it runs and is
; set back to BASIC's main loop ($A483) first thing.
stub_load:
.org STUB
	lda #$83		; IMAIN back to BASIC's main loop
	sta $0302
	lda #$a4
	sta $0303
	lda #0			; black border and background
	sta $d020
	sta $d021
	lda #$93		; clear the screen
	jsr PRINT
	jsr SETMSG
	lda #name_end-name
	ldx #<name
	ldy #>name
	jsr SETNAM
	lda #1			; secondary address 1: to the file's own address
	sta $b9
	lda #0			; load
	jsr LOAD
	jsr LINKPRG
	lda #0
	sta STUB		; Image reads $02A7 as its typed-ahead key buffer
				; (0: empty); left as this code, it would feed
				; Image garbage keys that abort its screens
	jsr CLRVAR
	jmp NEWSTT		; RUN
name:	.byte "IMAGE 3.0"
name_end:
	.res $0300-*, 0
	.word $e38b		; $0300 IERROR (stock)
	.word STUB		; $0302 IMAIN: the loader
.reloc
stub_end:
