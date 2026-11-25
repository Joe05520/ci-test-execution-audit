#include <array>
#include <cstddef>
#include <iostream>
#include <string_view>

using Vector = std::array<int, 4>;

int dot_scalar(const Vector& left, const Vector& right)
{
    int sum = 0;
    for (std::size_t index = 0; index < left.size(); ++index) {
        sum += left[index] * right[index];
    }
    return sum;
}

int dot_pairwise(const Vector& left, const Vector& right)
{
    const int first_pair = left[0] * right[0] + left[1] * right[1];
    const int second_pair = left[2] * right[2] + left[3] * right[3];
    return first_pair + second_pair;
}

int main(int argc, char** argv)
{
    if (argc != 2) {
        std::cerr << "usage: dot_check <scalar|pairwise>\n";
        return 2;
    }

    const Vector left{1, -2, 3, 4};
    const Vector right{5, 6, -7, 8};
    const std::string_view requested_backend{argv[1]};
    int result;
    if (requested_backend == "scalar") {
        result = dot_scalar(left, right);
        std::cout << "CI_AUDIT_BACKEND=scalar\n";
    } else if (requested_backend == "pairwise") {
        result = dot_pairwise(left, right);
        std::cout << "CI_AUDIT_BACKEND=pairwise\n";
    } else {
        std::cerr << "unknown backend: " << requested_backend << '\n';
        return 2;
    }

    constexpr int expected = 4;
    if (result != expected) {
        std::cerr << "expected " << expected << ", got " << result << '\n';
        return 1;
    }
    return 0;
}
