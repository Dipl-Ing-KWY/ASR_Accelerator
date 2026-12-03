/*
 * Review-only ARM EABI PID 1 candidate for a RAM maintenance boot.
 *
 * This file has not been cross-built or selected into an initramfs. It uses
 * only Linux EABI syscalls and inherited file descriptor 1.
 */

	.syntax unified
	.arch armv7-a
	.arm
	.section .rodata
	.align 2
ready_message:
	.ascii "ASR PID1 ready\n"
.equ ready_message_size, . - ready_message

	.text
	.align 2
	.global _start
	.type _start, %function
_start:
	/*
	 * Make at most one nonblocking console write. If fd 1 is unavailable,
	 * fcntl fails, or the write would block, proceed directly to idle.
	 */
	mov	r0, #1			@ inherited stdout
	mov	r1, #3			@ F_GETFL
	mov	r2, #0
	mov	r7, #55			@ __NR_fcntl
	svc	#0
	cmp	r0, #0
	blt	idle

	mov	r2, #0x800		@ O_NONBLOCK
	orr	r2, r2, r0
	mov	r0, #1
	mov	r1, #4			@ F_SETFL
	mov	r7, #55
	svc	#0
	cmp	r0, #0
	blt	idle

	mov	r0, #1
	ldr	r1, =ready_message
	mov	r2, #ready_message_size
	mov	r7, #4			@ __NR_write
	svc	#0			@ one bounded attempt, no retry

idle:
	mov	r7, #29			@ __NR_pause
	svc	#0
	b	idle			@ resume idle after any handled signal
	.size _start, . - _start

	.section .note.GNU-stack,"",%progbits
