(module
  (import "wasi_snapshot_preview1" "args_get"
    (func $args_get (param i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "fd_write"
    (func $fd_write (param i32 i32 i32 i32) (result i32)))
  (memory (export "memory") 1)
  (func (export "_start")
    (local $arg_ptr i32)
    (local $arg_len i32)
    ;; WASI argv[1] is the bounded JSON request.
    (drop (call $args_get (i32.const 16008) (i32.const 16016)))
    (local.set $arg_ptr (i32.load (i32.const 16012)))
    (local.set $arg_len (i32.const 0))
    ;; Find the terminating NUL without assuming an argv[0] length.
    (block $done
      (loop $scan
        (local.get $arg_ptr)
        (i32.load8_u)
        (i32.eqz)
        (br_if $done)
        (local.set $arg_ptr (i32.add (local.get $arg_ptr) (i32.const 1)))
        (local.set $arg_len (i32.add (local.get $arg_len) (i32.const 1)))
        (br $scan)
      )
    )
    ;; The original argv[1] pointer is one word before the current scan pointer.
    (i32.store (i32.const 40000) (i32.sub (local.get $arg_ptr) (local.get $arg_len)))
    (i32.store (i32.const 40004) (local.get $arg_len))
    (i32.store (i32.const 40008) (i32.const 0))
    (drop (call $fd_write (i32.const 1) (i32.const 40000) (i32.const 1) (i32.const 40008)))
  )
)
