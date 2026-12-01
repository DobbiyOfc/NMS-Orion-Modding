EXTERN g_winmm_procs:QWORD
EXTERN OrionWinmmLazyResolve:PROC
.CODE
ALIGN 16
OrionWinmmLazyDispatch PROC
    ; Expects export index in R10, preserves RCX/RDX/R8/R9 across call
    push rcx
    push rdx
    push r8
    push r9
    sub rsp, 40 ; 32-byte shadow space + 8-byte alignment (4 pushes = 32, + ret addr 8 => 40 => 16-byte aligned)
    mov rcx, r10
    call OrionWinmmLazyResolve
    add rsp, 40
    pop r9
    pop r8
    pop rdx
    pop rcx
    test rax, rax
    jz @F
    jmp rax
@@:
    xor eax, eax
    ret
OrionWinmmLazyDispatch ENDP

OrionProxy_0 PROC
    mov rax, QWORD PTR [g_winmm_procs + 0]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 0
    jmp OrionWinmmLazyDispatch
OrionProxy_0 ENDP
OrionProxy_1 PROC
    mov rax, QWORD PTR [g_winmm_procs + 8]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 1
    jmp OrionWinmmLazyDispatch
OrionProxy_1 ENDP
OrionProxy_2 PROC
    mov rax, QWORD PTR [g_winmm_procs + 16]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 2
    jmp OrionWinmmLazyDispatch
OrionProxy_2 ENDP
OrionProxy_3 PROC
    mov rax, QWORD PTR [g_winmm_procs + 24]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 3
    jmp OrionWinmmLazyDispatch
OrionProxy_3 ENDP
OrionProxy_4 PROC
    mov rax, QWORD PTR [g_winmm_procs + 32]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 4
    jmp OrionWinmmLazyDispatch
OrionProxy_4 ENDP
OrionProxy_5 PROC
    mov rax, QWORD PTR [g_winmm_procs + 40]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 5
    jmp OrionWinmmLazyDispatch
OrionProxy_5 ENDP
OrionProxy_6 PROC
    mov rax, QWORD PTR [g_winmm_procs + 48]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 6
    jmp OrionWinmmLazyDispatch
OrionProxy_6 ENDP
OrionProxy_7 PROC
    mov rax, QWORD PTR [g_winmm_procs + 56]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 7
    jmp OrionWinmmLazyDispatch
OrionProxy_7 ENDP
OrionProxy_8 PROC
    mov rax, QWORD PTR [g_winmm_procs + 64]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 8
    jmp OrionWinmmLazyDispatch
OrionProxy_8 ENDP
OrionProxy_9 PROC
    mov rax, QWORD PTR [g_winmm_procs + 72]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 9
    jmp OrionWinmmLazyDispatch
OrionProxy_9 ENDP
OrionProxy_10 PROC
    mov rax, QWORD PTR [g_winmm_procs + 80]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 10
    jmp OrionWinmmLazyDispatch
OrionProxy_10 ENDP
OrionProxy_11 PROC
    mov rax, QWORD PTR [g_winmm_procs + 88]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 11
    jmp OrionWinmmLazyDispatch
OrionProxy_11 ENDP
OrionProxy_12 PROC
    mov rax, QWORD PTR [g_winmm_procs + 96]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 12
    jmp OrionWinmmLazyDispatch
OrionProxy_12 ENDP
OrionProxy_13 PROC
    mov rax, QWORD PTR [g_winmm_procs + 104]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 13
    jmp OrionWinmmLazyDispatch
OrionProxy_13 ENDP
OrionProxy_14 PROC
    mov rax, QWORD PTR [g_winmm_procs + 112]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 14
    jmp OrionWinmmLazyDispatch
OrionProxy_14 ENDP
OrionProxy_15 PROC
    mov rax, QWORD PTR [g_winmm_procs + 120]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 15
    jmp OrionWinmmLazyDispatch
OrionProxy_15 ENDP
OrionProxy_16 PROC
    mov rax, QWORD PTR [g_winmm_procs + 128]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 16
    jmp OrionWinmmLazyDispatch
OrionProxy_16 ENDP
OrionProxy_17 PROC
    mov rax, QWORD PTR [g_winmm_procs + 136]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 17
    jmp OrionWinmmLazyDispatch
OrionProxy_17 ENDP
OrionProxy_18 PROC
    mov rax, QWORD PTR [g_winmm_procs + 144]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 18
    jmp OrionWinmmLazyDispatch
OrionProxy_18 ENDP
OrionProxy_19 PROC
    mov rax, QWORD PTR [g_winmm_procs + 152]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 19
    jmp OrionWinmmLazyDispatch
OrionProxy_19 ENDP
OrionProxy_20 PROC
    mov rax, QWORD PTR [g_winmm_procs + 160]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 20
    jmp OrionWinmmLazyDispatch
OrionProxy_20 ENDP
OrionProxy_21 PROC
    mov rax, QWORD PTR [g_winmm_procs + 168]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 21
    jmp OrionWinmmLazyDispatch
OrionProxy_21 ENDP
OrionProxy_22 PROC
    mov rax, QWORD PTR [g_winmm_procs + 176]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 22
    jmp OrionWinmmLazyDispatch
OrionProxy_22 ENDP
OrionProxy_23 PROC
    mov rax, QWORD PTR [g_winmm_procs + 184]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 23
    jmp OrionWinmmLazyDispatch
OrionProxy_23 ENDP
OrionProxy_24 PROC
    mov rax, QWORD PTR [g_winmm_procs + 192]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 24
    jmp OrionWinmmLazyDispatch
OrionProxy_24 ENDP
OrionProxy_25 PROC
    mov rax, QWORD PTR [g_winmm_procs + 200]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 25
    jmp OrionWinmmLazyDispatch
OrionProxy_25 ENDP
OrionProxy_26 PROC
    mov rax, QWORD PTR [g_winmm_procs + 208]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 26
    jmp OrionWinmmLazyDispatch
OrionProxy_26 ENDP
OrionProxy_27 PROC
    mov rax, QWORD PTR [g_winmm_procs + 216]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 27
    jmp OrionWinmmLazyDispatch
OrionProxy_27 ENDP
OrionProxy_28 PROC
    mov rax, QWORD PTR [g_winmm_procs + 224]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 28
    jmp OrionWinmmLazyDispatch
OrionProxy_28 ENDP
OrionProxy_29 PROC
    mov rax, QWORD PTR [g_winmm_procs + 232]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 29
    jmp OrionWinmmLazyDispatch
OrionProxy_29 ENDP
OrionProxy_30 PROC
    mov rax, QWORD PTR [g_winmm_procs + 240]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 30
    jmp OrionWinmmLazyDispatch
OrionProxy_30 ENDP
OrionProxy_31 PROC
    mov rax, QWORD PTR [g_winmm_procs + 248]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 31
    jmp OrionWinmmLazyDispatch
OrionProxy_31 ENDP
OrionProxy_32 PROC
    mov rax, QWORD PTR [g_winmm_procs + 256]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 32
    jmp OrionWinmmLazyDispatch
OrionProxy_32 ENDP
OrionProxy_33 PROC
    mov rax, QWORD PTR [g_winmm_procs + 264]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 33
    jmp OrionWinmmLazyDispatch
OrionProxy_33 ENDP
OrionProxy_34 PROC
    mov rax, QWORD PTR [g_winmm_procs + 272]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 34
    jmp OrionWinmmLazyDispatch
OrionProxy_34 ENDP
OrionProxy_35 PROC
    mov rax, QWORD PTR [g_winmm_procs + 280]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 35
    jmp OrionWinmmLazyDispatch
OrionProxy_35 ENDP
OrionProxy_36 PROC
    mov rax, QWORD PTR [g_winmm_procs + 288]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 36
    jmp OrionWinmmLazyDispatch
OrionProxy_36 ENDP
OrionProxy_37 PROC
    mov rax, QWORD PTR [g_winmm_procs + 296]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 37
    jmp OrionWinmmLazyDispatch
OrionProxy_37 ENDP
OrionProxy_38 PROC
    mov rax, QWORD PTR [g_winmm_procs + 304]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 38
    jmp OrionWinmmLazyDispatch
OrionProxy_38 ENDP
OrionProxy_39 PROC
    mov rax, QWORD PTR [g_winmm_procs + 312]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 39
    jmp OrionWinmmLazyDispatch
OrionProxy_39 ENDP
OrionProxy_40 PROC
    mov rax, QWORD PTR [g_winmm_procs + 320]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 40
    jmp OrionWinmmLazyDispatch
OrionProxy_40 ENDP
OrionProxy_41 PROC
    mov rax, QWORD PTR [g_winmm_procs + 328]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 41
    jmp OrionWinmmLazyDispatch
OrionProxy_41 ENDP
OrionProxy_42 PROC
    mov rax, QWORD PTR [g_winmm_procs + 336]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 42
    jmp OrionWinmmLazyDispatch
OrionProxy_42 ENDP
OrionProxy_43 PROC
    mov rax, QWORD PTR [g_winmm_procs + 344]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 43
    jmp OrionWinmmLazyDispatch
OrionProxy_43 ENDP
OrionProxy_44 PROC
    mov rax, QWORD PTR [g_winmm_procs + 352]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 44
    jmp OrionWinmmLazyDispatch
OrionProxy_44 ENDP
OrionProxy_45 PROC
    mov rax, QWORD PTR [g_winmm_procs + 360]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 45
    jmp OrionWinmmLazyDispatch
OrionProxy_45 ENDP
OrionProxy_46 PROC
    mov rax, QWORD PTR [g_winmm_procs + 368]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 46
    jmp OrionWinmmLazyDispatch
OrionProxy_46 ENDP
OrionProxy_47 PROC
    mov rax, QWORD PTR [g_winmm_procs + 376]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 47
    jmp OrionWinmmLazyDispatch
OrionProxy_47 ENDP
OrionProxy_48 PROC
    mov rax, QWORD PTR [g_winmm_procs + 384]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 48
    jmp OrionWinmmLazyDispatch
OrionProxy_48 ENDP
OrionProxy_49 PROC
    mov rax, QWORD PTR [g_winmm_procs + 392]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 49
    jmp OrionWinmmLazyDispatch
OrionProxy_49 ENDP
OrionProxy_50 PROC
    mov rax, QWORD PTR [g_winmm_procs + 400]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 50
    jmp OrionWinmmLazyDispatch
OrionProxy_50 ENDP
OrionProxy_51 PROC
    mov rax, QWORD PTR [g_winmm_procs + 408]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 51
    jmp OrionWinmmLazyDispatch
OrionProxy_51 ENDP
OrionProxy_52 PROC
    mov rax, QWORD PTR [g_winmm_procs + 416]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 52
    jmp OrionWinmmLazyDispatch
OrionProxy_52 ENDP
OrionProxy_53 PROC
    mov rax, QWORD PTR [g_winmm_procs + 424]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 53
    jmp OrionWinmmLazyDispatch
OrionProxy_53 ENDP
OrionProxy_54 PROC
    mov rax, QWORD PTR [g_winmm_procs + 432]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 54
    jmp OrionWinmmLazyDispatch
OrionProxy_54 ENDP
OrionProxy_55 PROC
    mov rax, QWORD PTR [g_winmm_procs + 440]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 55
    jmp OrionWinmmLazyDispatch
OrionProxy_55 ENDP
OrionProxy_56 PROC
    mov rax, QWORD PTR [g_winmm_procs + 448]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 56
    jmp OrionWinmmLazyDispatch
OrionProxy_56 ENDP
OrionProxy_57 PROC
    mov rax, QWORD PTR [g_winmm_procs + 456]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 57
    jmp OrionWinmmLazyDispatch
OrionProxy_57 ENDP
OrionProxy_58 PROC
    mov rax, QWORD PTR [g_winmm_procs + 464]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 58
    jmp OrionWinmmLazyDispatch
OrionProxy_58 ENDP
OrionProxy_59 PROC
    mov rax, QWORD PTR [g_winmm_procs + 472]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 59
    jmp OrionWinmmLazyDispatch
OrionProxy_59 ENDP
OrionProxy_60 PROC
    mov rax, QWORD PTR [g_winmm_procs + 480]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 60
    jmp OrionWinmmLazyDispatch
OrionProxy_60 ENDP
OrionProxy_61 PROC
    mov rax, QWORD PTR [g_winmm_procs + 488]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 61
    jmp OrionWinmmLazyDispatch
OrionProxy_61 ENDP
OrionProxy_62 PROC
    mov rax, QWORD PTR [g_winmm_procs + 496]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 62
    jmp OrionWinmmLazyDispatch
OrionProxy_62 ENDP
OrionProxy_63 PROC
    mov rax, QWORD PTR [g_winmm_procs + 504]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 63
    jmp OrionWinmmLazyDispatch
OrionProxy_63 ENDP
OrionProxy_64 PROC
    mov rax, QWORD PTR [g_winmm_procs + 512]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 64
    jmp OrionWinmmLazyDispatch
OrionProxy_64 ENDP
OrionProxy_65 PROC
    mov rax, QWORD PTR [g_winmm_procs + 520]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 65
    jmp OrionWinmmLazyDispatch
OrionProxy_65 ENDP
OrionProxy_66 PROC
    mov rax, QWORD PTR [g_winmm_procs + 528]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 66
    jmp OrionWinmmLazyDispatch
OrionProxy_66 ENDP
OrionProxy_67 PROC
    mov rax, QWORD PTR [g_winmm_procs + 536]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 67
    jmp OrionWinmmLazyDispatch
OrionProxy_67 ENDP
OrionProxy_68 PROC
    mov rax, QWORD PTR [g_winmm_procs + 544]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 68
    jmp OrionWinmmLazyDispatch
OrionProxy_68 ENDP
OrionProxy_69 PROC
    mov rax, QWORD PTR [g_winmm_procs + 552]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 69
    jmp OrionWinmmLazyDispatch
OrionProxy_69 ENDP
OrionProxy_70 PROC
    mov rax, QWORD PTR [g_winmm_procs + 560]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 70
    jmp OrionWinmmLazyDispatch
OrionProxy_70 ENDP
OrionProxy_71 PROC
    mov rax, QWORD PTR [g_winmm_procs + 568]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 71
    jmp OrionWinmmLazyDispatch
OrionProxy_71 ENDP
OrionProxy_72 PROC
    mov rax, QWORD PTR [g_winmm_procs + 576]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 72
    jmp OrionWinmmLazyDispatch
OrionProxy_72 ENDP
OrionProxy_73 PROC
    mov rax, QWORD PTR [g_winmm_procs + 584]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 73
    jmp OrionWinmmLazyDispatch
OrionProxy_73 ENDP
OrionProxy_74 PROC
    mov rax, QWORD PTR [g_winmm_procs + 592]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 74
    jmp OrionWinmmLazyDispatch
OrionProxy_74 ENDP
OrionProxy_75 PROC
    mov rax, QWORD PTR [g_winmm_procs + 600]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 75
    jmp OrionWinmmLazyDispatch
OrionProxy_75 ENDP
OrionProxy_76 PROC
    mov rax, QWORD PTR [g_winmm_procs + 608]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 76
    jmp OrionWinmmLazyDispatch
OrionProxy_76 ENDP
OrionProxy_77 PROC
    mov rax, QWORD PTR [g_winmm_procs + 616]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 77
    jmp OrionWinmmLazyDispatch
OrionProxy_77 ENDP
OrionProxy_78 PROC
    mov rax, QWORD PTR [g_winmm_procs + 624]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 78
    jmp OrionWinmmLazyDispatch
OrionProxy_78 ENDP
OrionProxy_79 PROC
    mov rax, QWORD PTR [g_winmm_procs + 632]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 79
    jmp OrionWinmmLazyDispatch
OrionProxy_79 ENDP
OrionProxy_80 PROC
    mov rax, QWORD PTR [g_winmm_procs + 640]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 80
    jmp OrionWinmmLazyDispatch
OrionProxy_80 ENDP
OrionProxy_81 PROC
    mov rax, QWORD PTR [g_winmm_procs + 648]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 81
    jmp OrionWinmmLazyDispatch
OrionProxy_81 ENDP
OrionProxy_82 PROC
    mov rax, QWORD PTR [g_winmm_procs + 656]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 82
    jmp OrionWinmmLazyDispatch
OrionProxy_82 ENDP
OrionProxy_83 PROC
    mov rax, QWORD PTR [g_winmm_procs + 664]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 83
    jmp OrionWinmmLazyDispatch
OrionProxy_83 ENDP
OrionProxy_84 PROC
    mov rax, QWORD PTR [g_winmm_procs + 672]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 84
    jmp OrionWinmmLazyDispatch
OrionProxy_84 ENDP
OrionProxy_85 PROC
    mov rax, QWORD PTR [g_winmm_procs + 680]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 85
    jmp OrionWinmmLazyDispatch
OrionProxy_85 ENDP
OrionProxy_86 PROC
    mov rax, QWORD PTR [g_winmm_procs + 688]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 86
    jmp OrionWinmmLazyDispatch
OrionProxy_86 ENDP
OrionProxy_87 PROC
    mov rax, QWORD PTR [g_winmm_procs + 696]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 87
    jmp OrionWinmmLazyDispatch
OrionProxy_87 ENDP
OrionProxy_88 PROC
    mov rax, QWORD PTR [g_winmm_procs + 704]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 88
    jmp OrionWinmmLazyDispatch
OrionProxy_88 ENDP
OrionProxy_89 PROC
    mov rax, QWORD PTR [g_winmm_procs + 712]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 89
    jmp OrionWinmmLazyDispatch
OrionProxy_89 ENDP
OrionProxy_90 PROC
    mov rax, QWORD PTR [g_winmm_procs + 720]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 90
    jmp OrionWinmmLazyDispatch
OrionProxy_90 ENDP
OrionProxy_91 PROC
    mov rax, QWORD PTR [g_winmm_procs + 728]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 91
    jmp OrionWinmmLazyDispatch
OrionProxy_91 ENDP
OrionProxy_92 PROC
    mov rax, QWORD PTR [g_winmm_procs + 736]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 92
    jmp OrionWinmmLazyDispatch
OrionProxy_92 ENDP
OrionProxy_93 PROC
    mov rax, QWORD PTR [g_winmm_procs + 744]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 93
    jmp OrionWinmmLazyDispatch
OrionProxy_93 ENDP
OrionProxy_94 PROC
    mov rax, QWORD PTR [g_winmm_procs + 752]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 94
    jmp OrionWinmmLazyDispatch
OrionProxy_94 ENDP
OrionProxy_95 PROC
    mov rax, QWORD PTR [g_winmm_procs + 760]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 95
    jmp OrionWinmmLazyDispatch
OrionProxy_95 ENDP
OrionProxy_96 PROC
    mov rax, QWORD PTR [g_winmm_procs + 768]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 96
    jmp OrionWinmmLazyDispatch
OrionProxy_96 ENDP
OrionProxy_97 PROC
    mov rax, QWORD PTR [g_winmm_procs + 776]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 97
    jmp OrionWinmmLazyDispatch
OrionProxy_97 ENDP
OrionProxy_98 PROC
    mov rax, QWORD PTR [g_winmm_procs + 784]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 98
    jmp OrionWinmmLazyDispatch
OrionProxy_98 ENDP
OrionProxy_99 PROC
    mov rax, QWORD PTR [g_winmm_procs + 792]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 99
    jmp OrionWinmmLazyDispatch
OrionProxy_99 ENDP
OrionProxy_100 PROC
    mov rax, QWORD PTR [g_winmm_procs + 800]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 100
    jmp OrionWinmmLazyDispatch
OrionProxy_100 ENDP
OrionProxy_101 PROC
    mov rax, QWORD PTR [g_winmm_procs + 808]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 101
    jmp OrionWinmmLazyDispatch
OrionProxy_101 ENDP
OrionProxy_102 PROC
    mov rax, QWORD PTR [g_winmm_procs + 816]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 102
    jmp OrionWinmmLazyDispatch
OrionProxy_102 ENDP
OrionProxy_103 PROC
    mov rax, QWORD PTR [g_winmm_procs + 824]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 103
    jmp OrionWinmmLazyDispatch
OrionProxy_103 ENDP
OrionProxy_104 PROC
    mov rax, QWORD PTR [g_winmm_procs + 832]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 104
    jmp OrionWinmmLazyDispatch
OrionProxy_104 ENDP
OrionProxy_105 PROC
    mov rax, QWORD PTR [g_winmm_procs + 840]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 105
    jmp OrionWinmmLazyDispatch
OrionProxy_105 ENDP
OrionProxy_106 PROC
    mov rax, QWORD PTR [g_winmm_procs + 848]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 106
    jmp OrionWinmmLazyDispatch
OrionProxy_106 ENDP
OrionProxy_107 PROC
    mov rax, QWORD PTR [g_winmm_procs + 856]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 107
    jmp OrionWinmmLazyDispatch
OrionProxy_107 ENDP
OrionProxy_108 PROC
    mov rax, QWORD PTR [g_winmm_procs + 864]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 108
    jmp OrionWinmmLazyDispatch
OrionProxy_108 ENDP
OrionProxy_109 PROC
    mov rax, QWORD PTR [g_winmm_procs + 872]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 109
    jmp OrionWinmmLazyDispatch
OrionProxy_109 ENDP
OrionProxy_110 PROC
    mov rax, QWORD PTR [g_winmm_procs + 880]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 110
    jmp OrionWinmmLazyDispatch
OrionProxy_110 ENDP
OrionProxy_111 PROC
    mov rax, QWORD PTR [g_winmm_procs + 888]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 111
    jmp OrionWinmmLazyDispatch
OrionProxy_111 ENDP
OrionProxy_112 PROC
    mov rax, QWORD PTR [g_winmm_procs + 896]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 112
    jmp OrionWinmmLazyDispatch
OrionProxy_112 ENDP
OrionProxy_113 PROC
    mov rax, QWORD PTR [g_winmm_procs + 904]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 113
    jmp OrionWinmmLazyDispatch
OrionProxy_113 ENDP
OrionProxy_114 PROC
    mov rax, QWORD PTR [g_winmm_procs + 912]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 114
    jmp OrionWinmmLazyDispatch
OrionProxy_114 ENDP
OrionProxy_115 PROC
    mov rax, QWORD PTR [g_winmm_procs + 920]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 115
    jmp OrionWinmmLazyDispatch
OrionProxy_115 ENDP
OrionProxy_116 PROC
    mov rax, QWORD PTR [g_winmm_procs + 928]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 116
    jmp OrionWinmmLazyDispatch
OrionProxy_116 ENDP
OrionProxy_117 PROC
    mov rax, QWORD PTR [g_winmm_procs + 936]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 117
    jmp OrionWinmmLazyDispatch
OrionProxy_117 ENDP
OrionProxy_118 PROC
    mov rax, QWORD PTR [g_winmm_procs + 944]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 118
    jmp OrionWinmmLazyDispatch
OrionProxy_118 ENDP
OrionProxy_119 PROC
    mov rax, QWORD PTR [g_winmm_procs + 952]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 119
    jmp OrionWinmmLazyDispatch
OrionProxy_119 ENDP
OrionProxy_120 PROC
    mov rax, QWORD PTR [g_winmm_procs + 960]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 120
    jmp OrionWinmmLazyDispatch
OrionProxy_120 ENDP
OrionProxy_121 PROC
    mov rax, QWORD PTR [g_winmm_procs + 968]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 121
    jmp OrionWinmmLazyDispatch
OrionProxy_121 ENDP
OrionProxy_122 PROC
    mov rax, QWORD PTR [g_winmm_procs + 976]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 122
    jmp OrionWinmmLazyDispatch
OrionProxy_122 ENDP
OrionProxy_123 PROC
    mov rax, QWORD PTR [g_winmm_procs + 984]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 123
    jmp OrionWinmmLazyDispatch
OrionProxy_123 ENDP
OrionProxy_124 PROC
    mov rax, QWORD PTR [g_winmm_procs + 992]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 124
    jmp OrionWinmmLazyDispatch
OrionProxy_124 ENDP
OrionProxy_125 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1000]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 125
    jmp OrionWinmmLazyDispatch
OrionProxy_125 ENDP
OrionProxy_126 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1008]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 126
    jmp OrionWinmmLazyDispatch
OrionProxy_126 ENDP
OrionProxy_127 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1016]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 127
    jmp OrionWinmmLazyDispatch
OrionProxy_127 ENDP
OrionProxy_128 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1024]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 128
    jmp OrionWinmmLazyDispatch
OrionProxy_128 ENDP
OrionProxy_129 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1032]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 129
    jmp OrionWinmmLazyDispatch
OrionProxy_129 ENDP
OrionProxy_130 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1040]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 130
    jmp OrionWinmmLazyDispatch
OrionProxy_130 ENDP
OrionProxy_131 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1048]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 131
    jmp OrionWinmmLazyDispatch
OrionProxy_131 ENDP
OrionProxy_132 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1056]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 132
    jmp OrionWinmmLazyDispatch
OrionProxy_132 ENDP
OrionProxy_133 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1064]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 133
    jmp OrionWinmmLazyDispatch
OrionProxy_133 ENDP
OrionProxy_134 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1072]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 134
    jmp OrionWinmmLazyDispatch
OrionProxy_134 ENDP
OrionProxy_135 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1080]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 135
    jmp OrionWinmmLazyDispatch
OrionProxy_135 ENDP
OrionProxy_136 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1088]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 136
    jmp OrionWinmmLazyDispatch
OrionProxy_136 ENDP
OrionProxy_137 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1096]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 137
    jmp OrionWinmmLazyDispatch
OrionProxy_137 ENDP
OrionProxy_138 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1104]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 138
    jmp OrionWinmmLazyDispatch
OrionProxy_138 ENDP
OrionProxy_139 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1112]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 139
    jmp OrionWinmmLazyDispatch
OrionProxy_139 ENDP
OrionProxy_140 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1120]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 140
    jmp OrionWinmmLazyDispatch
OrionProxy_140 ENDP
OrionProxy_141 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1128]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 141
    jmp OrionWinmmLazyDispatch
OrionProxy_141 ENDP
OrionProxy_142 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1136]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 142
    jmp OrionWinmmLazyDispatch
OrionProxy_142 ENDP
OrionProxy_143 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1144]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 143
    jmp OrionWinmmLazyDispatch
OrionProxy_143 ENDP
OrionProxy_144 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1152]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 144
    jmp OrionWinmmLazyDispatch
OrionProxy_144 ENDP
OrionProxy_145 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1160]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 145
    jmp OrionWinmmLazyDispatch
OrionProxy_145 ENDP
OrionProxy_146 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1168]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 146
    jmp OrionWinmmLazyDispatch
OrionProxy_146 ENDP
OrionProxy_147 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1176]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 147
    jmp OrionWinmmLazyDispatch
OrionProxy_147 ENDP
OrionProxy_148 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1184]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 148
    jmp OrionWinmmLazyDispatch
OrionProxy_148 ENDP
OrionProxy_149 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1192]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 149
    jmp OrionWinmmLazyDispatch
OrionProxy_149 ENDP
OrionProxy_150 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1200]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 150
    jmp OrionWinmmLazyDispatch
OrionProxy_150 ENDP
OrionProxy_151 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1208]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 151
    jmp OrionWinmmLazyDispatch
OrionProxy_151 ENDP
OrionProxy_152 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1216]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 152
    jmp OrionWinmmLazyDispatch
OrionProxy_152 ENDP
OrionProxy_153 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1224]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 153
    jmp OrionWinmmLazyDispatch
OrionProxy_153 ENDP
OrionProxy_154 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1232]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 154
    jmp OrionWinmmLazyDispatch
OrionProxy_154 ENDP
OrionProxy_155 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1240]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 155
    jmp OrionWinmmLazyDispatch
OrionProxy_155 ENDP
OrionProxy_156 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1248]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 156
    jmp OrionWinmmLazyDispatch
OrionProxy_156 ENDP
OrionProxy_157 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1256]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 157
    jmp OrionWinmmLazyDispatch
OrionProxy_157 ENDP
OrionProxy_158 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1264]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 158
    jmp OrionWinmmLazyDispatch
OrionProxy_158 ENDP
OrionProxy_159 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1272]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 159
    jmp OrionWinmmLazyDispatch
OrionProxy_159 ENDP
OrionProxy_160 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1280]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 160
    jmp OrionWinmmLazyDispatch
OrionProxy_160 ENDP
OrionProxy_161 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1288]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 161
    jmp OrionWinmmLazyDispatch
OrionProxy_161 ENDP
OrionProxy_162 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1296]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 162
    jmp OrionWinmmLazyDispatch
OrionProxy_162 ENDP
OrionProxy_163 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1304]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 163
    jmp OrionWinmmLazyDispatch
OrionProxy_163 ENDP
OrionProxy_164 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1312]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 164
    jmp OrionWinmmLazyDispatch
OrionProxy_164 ENDP
OrionProxy_165 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1320]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 165
    jmp OrionWinmmLazyDispatch
OrionProxy_165 ENDP
OrionProxy_166 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1328]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 166
    jmp OrionWinmmLazyDispatch
OrionProxy_166 ENDP
OrionProxy_167 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1336]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 167
    jmp OrionWinmmLazyDispatch
OrionProxy_167 ENDP
OrionProxy_168 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1344]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 168
    jmp OrionWinmmLazyDispatch
OrionProxy_168 ENDP
OrionProxy_169 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1352]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 169
    jmp OrionWinmmLazyDispatch
OrionProxy_169 ENDP
OrionProxy_170 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1360]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 170
    jmp OrionWinmmLazyDispatch
OrionProxy_170 ENDP
OrionProxy_171 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1368]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 171
    jmp OrionWinmmLazyDispatch
OrionProxy_171 ENDP
OrionProxy_172 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1376]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 172
    jmp OrionWinmmLazyDispatch
OrionProxy_172 ENDP
OrionProxy_173 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1384]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 173
    jmp OrionWinmmLazyDispatch
OrionProxy_173 ENDP
OrionProxy_174 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1392]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 174
    jmp OrionWinmmLazyDispatch
OrionProxy_174 ENDP
OrionProxy_175 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1400]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 175
    jmp OrionWinmmLazyDispatch
OrionProxy_175 ENDP
OrionProxy_176 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1408]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 176
    jmp OrionWinmmLazyDispatch
OrionProxy_176 ENDP
OrionProxy_177 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1416]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 177
    jmp OrionWinmmLazyDispatch
OrionProxy_177 ENDP
OrionProxy_178 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1424]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 178
    jmp OrionWinmmLazyDispatch
OrionProxy_178 ENDP
OrionProxy_179 PROC
    mov rax, QWORD PTR [g_winmm_procs + 1432]
    test rax, rax
    jz @F
    jmp rax
@@:
    mov r10d, 179
    jmp OrionWinmmLazyDispatch
OrionProxy_179 ENDP
END
