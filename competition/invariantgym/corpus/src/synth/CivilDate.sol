// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Proleptic Gregorian calendar. Day 0 = 1970-01-01. Valid years 1970..9999.
/// toDays(y, m, d) reverts "date" for an invalid date; fromDays inverts it. weekday: 0 = Monday .. 6 = Sunday
/// (1970-01-01 was a Thursday). isLeap follows the 4/100/400 rule.
contract CivilDate {
    function isLeap(uint256 y) public pure returns (bool) {
        return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
    }

    function monthDays(uint256 y, uint256 m) public pure returns (uint256) {
        require(m >= 1 && m <= 12, "date");
        if (m == 2) return isLeap(y) ? 29 : 28;
        if (m == 4 || m == 6 || m == 9 || m == 11) return 30;
        return 31;
    }

    function toDays(uint256 y, uint256 m, uint256 d) public pure returns (uint256 days_) {
        require(y >= 1970 && y <= 9999, "date");
        require(m >= 1 && m <= 12 && d >= 1 && d <= monthDays(y, m), "date");
        for (uint256 yy = 1970; yy < y; yy++) days_ += isLeap(yy) ? 366 : 365;
        for (uint256 mm = 1; mm < m; mm++) days_ += monthDays(y, mm);
        days_ += d - 1;
    }

    function fromDays(uint256 days_) external pure returns (uint256 y, uint256 m, uint256 d) {
        y = 1970;
        while (true) {
            uint256 len = isLeap(y) ? 366 : 365;
            if (days_ < len) break;
            days_ -= len;
            y++;
        }
        require(y <= 9999, "date");
        m = 1;
        while (days_ >= monthDays(y, m)) { days_ -= monthDays(y, m); m++; }
        d = days_ + 1;
    }

    function weekday(uint256 days_) external pure returns (uint256) { return (days_ + 3) % 7; }
}
