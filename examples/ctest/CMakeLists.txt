cmake_minimum_required(VERSION 3.21)
project(ci_audit_demo LANGUAGES CXX)

enable_testing()
add_executable(dot_check dot_check.cpp)
target_compile_features(dot_check PRIVATE cxx_std_17)

add_test(NAME dot.scalar COMMAND dot_check scalar)
add_test(NAME dot.pairwise COMMAND dot_check pairwise)
