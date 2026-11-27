; AnsiScreens: ANSI art goes to ANSI callers byte for byte.
;
; A hook on Image BBS 3.0's file display (&,3, ML function 3). That code
; is a 1K bank Image keeps under the KERNAL at $FC00 and swaps into $C000
; to run; on disk it is "ml 3.0" $9C00-$9FFF. The hook goes into the
; bank's free space ($C344-$C3FF: zeros after the bank's last table; only
; ML function 21 can read past that table, and nothing calls it: with the
; zeros it would write to $0000) and the bank's entry jump ($C000, JMP
; $C03C) points here. tools/patch_ansi.py applies it.
;
; Callers in ANSI mode (Image flag 18) and a file that starts with ESC:
; the console shows "[ANSI <file>]" and the file goes to the RS232
; driver untouched: no translation, no MCI. Everything else (other
; callers, other files, the slow display &,3,f,n) is Image's own code.

.setcpu "6502"

ORIG	= $c03c		; the bank's display routine
FILENO	= $07f7		; Image: the file being displayed
FLAGS	= $1302		; Image flags 16-23: bit 2 = 18, ANSI
ANSI	= $04
PUT	= $080c		; RS232 driver: send A (keeps A, X, Y)
GETINV	= $032a		; KERNAL GETIN vector (Image's reader, &,2, uses GETIN)
STATUS	= $90
FNLEN	= $b7		; KERNAL: name of the last OPEN (the screen's:
FNADR	= $bb		; im line 4 opens it, then only INPUT#15 runs)
CHKIN	= $ffc6
CHRIN	= $ffcf
CHROUT	= $ffd2
CLRCHN	= $ffcc
ESC	= $1b

.segment "CODE"

; in place of JMP $C03C: X = file (0: the last one), Y = 0, or the delay
; of the slow display
hook:	cpy #0
	bne @orig		; slow display: Image's
	lda FLAGS
	and #ANSI
	beq @orig		; not an ANSI caller: Image's
	txa
	beq :+
	stx FILENO
:	ldx FILENO		; the first byte
	jsr CHKIN
	jsr CHRIN
	sta first		; (file 2 stays the input: Image's reader goes
	ldx STATUS		; on from here with its own CHKIN, as it does
	stx st			; line by line)
	cmp #ESC
	beq raw
	lda GETINV		; not ANSI art: Image's display. Its reader gets
	sta oldv		; bytes with GETIN, and its first GETIN gets the
	lda GETINV+1		; byte read here (once; then the vector is
	sta oldv+1		; Image's again)
	lda #<once
	sta GETINV
	lda #>once
	sta GETINV+1
	ldx FILENO
	ldy #0
	jsr ORIG		; this code is swapped out after &,3: the
	jmp restore		; vector must not be left pointing here, even
				; if Image never read it (&,3 returns nothing)
@orig:	jmp ORIG

once:	jsr restore
	lda first
	clc
	rts

restore: lda oldv
	sta GETINV
	lda oldv+1
	sta GETINV+1
	rts

; "[ANSI s.login 2 80]" on the console, then the file to the caller
raw:	ldx #0
:	lda text,x
	jsr CHROUT
	inx
	cpx #text_end-text
	bne :-
	ldy #0			; the name: after the drive's ":" (if there is
@skip:	cpy FNLEN		; one), up to ","
	beq @all
	lda (FNADR),y
	iny
	cmp #':'
	bne @skip
	beq @name
@all:	ldy #0
@name:	cpy FNLEN
	beq @close
	lda (FNADR),y
	cmp #','
	beq @close
	jsr CHROUT
	iny
	bne @name
@close:	lda #']'
	jsr CHROUT
	lda #13
	jsr CHROUT
	lda first		; the rest: file 2 is still the input; the
				; driver's put needs no channel
@send:	jsr PUT
	lda st			; the byte just sent was the last (EOI), or an
	bne @done		; error
	jsr CHRIN
	ldx STATUS
	stx st
	jmp @send
@done:	jmp CLRCHN

text:	.byte "[ANSI "
text_end:
first:	.byte 0
st:	.byte 0
oldv:	.word 0
