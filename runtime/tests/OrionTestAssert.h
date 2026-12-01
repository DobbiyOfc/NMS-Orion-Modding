#pragma once

#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>

namespace orion::test {

struct TestAssertionError : public std::runtime_error {
    using std::runtime_error::runtime_error;
};

} // namespace orion::test

#define ORION_TEST_ASSERT(cond)                                                          \
    do {                                                                                 \
        if (!(cond)) {                                                                   \
            std::ostringstream _orion_assert_oss;                                        \
            _orion_assert_oss << "[FAIL] " << __FILE__ << ":" << __LINE__                \
                              << ": Assertion failed: " << #cond;                        \
            std::cerr << _orion_assert_oss.str() << "\n";                                \
            throw ::orion::test::TestAssertionError(_orion_assert_oss.str());            \
        }                                                                                \
    } while (0)
