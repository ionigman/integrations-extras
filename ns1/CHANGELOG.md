# CHANGELOG - ns1

## 3.0.0 / 2026-12-16

***Removed***:

* Remove the `qps` metrics (`ns1.qps`, `ns1.qps.zone`, `ns1.qps.record`), the `qps` config option, and dashboard refs. QPS has been deprecated in the NS1 Connect API.
* Final cleanup for the `leases` and leases-per-second (`lps`) from the check.
  

***Changed***:

* Report all usage buckets that are new since the previous run, including growth of the last reported bucket, instead of only the latest bucket.
* Route metric extraction by metric key prefix, so zone and record names containing words such as `ttl`, `usage` or `billing` are no longer sent to the wrong extractor.
* Save the usage counters when a metric query fails mid-run, so counts already submitted are not submitted again on the next run.
* Log a warning when a metric cannot be extracted from an API response.
* Updated sample dashboard with current product information.

## 2.0.1 / 2026-04-06

***Fixed***

* Fixed inner loop in send_metrics to correctly iterate using a dictionary ([#2953](https://github.com/DataDog/integrations-extras/pull/2953))

## 2.0.0 / 2026-04-06

***Changed***:

* Bump minimum `datadog-checks-base` version for integrations missed during Python 3.13 compatibility bump ([#2957](https://github.com/DataDog/integrations-extras/pull/2957))

## 1.0.1 / 2025-08-14

***Added***:

* Reporting for records usage and limit

## 0.0.6

***Added***:

* Add API rate limit handler

## 0.0.5

***Added***:

* Update overview dashboard layout
* Added NS1 logo to dashboard
* New log entry to print metrics

***Fixed***:

* Fixed some typos

## 0.0.4

***Added***:

* Changes to configuration file to allow easier handling of zone records without specifying each record for the zone
* Changes to allow reporting of more than one network usage statistic
* Improved test coverage

## 0.0.1

***Added***:

* First version
