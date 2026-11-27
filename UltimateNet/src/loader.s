; ml.rs232.net: the Ultimate Net RS232 driver for Image BBS 3.0
;
; im loads this file to $C000 at boot instead of ml.rs232 when the RS232
; interface type (e.data record 32) is 2 and the Ultimate's network target
; answers, and calls it (&,16). It copies the driver (netdrv.s) to $0800 and
; $CF00, its one-time init code to $CA00 and more code to $9C00 and $9F00, and starts
; it. Only if BASIC ends at $9C00 or below (im patched), else it returns
; and leaves Image without a modem driver.

.setcpu "6502"

HIGHLEN	= $0100		; $CF00-$CFFF
INITLEN	= $0080		; $CA00-$CA7F

.segment "LOADADDR"
	.word $c000

.segment "LOADER"
	lda $38			; BASIC must end at $9C00 (patched im line
	cmp #$9d		; 3002), else $9C00-$9FFF is BASIC's: don't
	bcc :+			; install (Image runs without a modem)
	rts
:	ldx #4			; $0800-$0BFF
	ldy #0
@src:	lda net,y
@dst:	sta $0800,y
	iny
	bne @src
	inc @src+2
	inc @dst+2
	dex
	bne @src
	ldy #HIGHLEN-1
:	lda net+$400,y
	sta $cf00,y
	dey
	cpy #$ff
	bne :-
	ldy #INITLEN-1		; the init code, run once from $CA00
:	lda net+$400+HIGHLEN,y
	sta $ca00,y
	dey
	cpy #$ff
	bne :-
	ldy #0			; more code to $9C00 and $9F00
:	lda net+$400+HIGHLEN+INITLEN,y
	sta $9c00,y
	lda net+$500+HIGHLEN+INITLEN,y
	sta $9f00,y
	iny
	bne :-
	jmp $0800		; JMP init

net:
	.incbin "netdrv.bin"
