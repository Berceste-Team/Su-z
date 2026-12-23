// Thread calls used by the pump guard, in the form the RouterBridge library uses them.
#pragma once
#include <cstddef>
typedef struct k_thread* k_tid_t;
struct k_thread { int unused; };
typedef char k_thread_stack_t;
typedef void (*k_thread_entry_t)(void*, void*, void*);
#define K_NO_WAIT 0
k_thread_stack_t* k_thread_stack_alloc(size_t size, int flags);
k_tid_t k_thread_create(struct k_thread* thread, k_thread_stack_t* stack, size_t size,
                        k_thread_entry_t entry, void*, void*, void*, int priority, int options,
                        int delay);
int k_msleep(int ms);
