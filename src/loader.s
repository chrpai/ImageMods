; ml.rs232.net: the Ultimate Net RS232 driver for Image BBS 3.0
;
; im loads this file to $C000 at boot instead of ml.rs232 when the RS232
; interface type (e.data record 32) is 2 and the Ultimate's network target
; answers, and calls it (&,16). It copies the driver (netdrv.s) to $0800 and
; $CF00 and starts it.

.setcpu "6502"

HIGHLEN	= $00c0		; $CF00-$CFBF

.segment "LOADADDR"
	.word $c000

.segment "LOADER"
	ldx #4			; $0800-$0BFF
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
	jmp $0800

net:
	.incbin "netdrv.bin"
