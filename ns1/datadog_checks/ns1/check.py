import json
import time

from requests import codes
from requests.exceptions import ConnectionError, HTTPError, InvalidURL, Timeout

from datadog_checks.base import AgentCheck, ConfigurationError

from .ns1_url_utils import Ns1Url


class Ns1Check(AgentCheck):
    NS1_CACHE_KEY = "ns1.cache.key"
    NS1_SERVICE_CHECK = "ns1.can_connect"
    LOG_MSG_PREFIX = "NS1 API"
    MAX_RETRIES_ATTEMPTS_DEFAULT = 5

    def __init__(self, name, init_config, instances):
        super(Ns1Check, self).__init__(name, init_config, instances)

        self.get_usage_count()

        self.api_endpoint = self.instance.get("api_endpoint")
        if not self.api_endpoint:
            raise ConfigurationError('NS1 API endpoint must be specified in configuration')

        self.api_key = self.instance.get("api_key")
        if not self.api_key:
            raise ConfigurationError('NS1 API key must be specified in configuration')

        self.max_retry_attempts = self.instance.get("max_retry_attempts")
        if not self.max_retry_attempts:
            self.max_retry_attempts = self.MAX_RETRIES_ATTEMPTS_DEFAULT

        self.headers = {"X-NSONE-Key": self.api_key}

        self.metrics = self.instance.get("metrics")
        if not self.metrics or len(self.metrics) == 0:
            raise ConfigurationError('Invalid metrics config!')

        self.networks = self.instance.get("networks")
        if self.networks and len(self.networks) == 0:
            raise ConfigurationError('Invalid networks config!')

        self.query_params = self.instance.get("query_params")
        self.ns1 = Ns1Url(self.api_endpoint, self)
        self.pulsar_apps = {}

    def check(self, instance):
        self.log.info('Startup')

        # get counters from previous run
        self.get_usage_count()

        # create URLs to query API for all configured metrics
        check_url = self.create_url(self.metrics, self.query_params, self.networks)

        try:
            for k, v in check_url.items():
                url, name, tags, metric_type = v
                # Query API to get metrics
                res = self.get_stats(url)
                msg = '{prefix} Query URL: {url}'.format(prefix=self.LOG_MSG_PREFIX, url=url)
                self.log.info(msg)
                msg = '{prefix} result: {result}'.format(prefix=self.LOG_MSG_PREFIX, result=json.dumps(res))
                self.log.info(msg)
                if res:
                    # extract metric from API result.
                    val, status = self.extract_metric(k, res)
                    # send metric to datadog if extraction was successful
                    if status:
                        self.send_metrics(name, val, tags, metric_type)
        finally:
            # save counters for next run, even if a later metric failed, so that the deltas
            # already submitted in this run are not submitted again on the next one
            self.set_usage_count()
        msg = 'NS1 metrics check run for NS1 API endpoint %s was successful' % self.api_endpoint
        self.service_check(self.NS1_SERVICE_CHECK, AgentCheck.OK, message=msg)

    def get_pulsar_job_name_from_id(self, pulsar_job_id):
        for _, v in self.pulsar_apps.items():
            for job in v[1]:
                jobid = job["jobid"]
                if jobid == pulsar_job_id:
                    job_name = job["name"]
                    return job_name
        return ""

    def create_url(self, metrics, query_params, networks):
        # create dictionary with metrics name and url to check for all configured metrics in conf.yaml file
        check_url = {}

        for key, val in metrics.items():
            if key == "usage":
                network_names = None
                if networks and len(networks) > 0:
                    network_names = self.get_networks(networks)
                check_url.update(self.ns1.get_stats_url_usage(key, val, network_names))
            elif key == "account":
                check_url.update(self.ns1.get_zone_info_url(key, val))
                check_url.update(self.ns1.get_plan_details_url(key, val))
            elif key == "pulsar":
                check_url.update(self.ns1.get_pulsar_url(query_params))
            elif key == "pulsar_by_app":
                self.pulsar_apps = self.get_pulsar_applications()
                check_url.update(self.ns1.get_pulsar_by_app_url(val, self.pulsar_apps, query_params))
            elif key == "pulsar_by_record":
                check_url.update(self.ns1.get_pulsar_by_record_url(val, query_params))

        return check_url

    def get_networks(self, networks):
        url = "{apiendpoint}/v1/networks".format(apiendpoint=self.api_endpoint)
        res = self.get_stats(url)
        msg = 'Get networks API Query URL: {url}'.format(url=url)
        self.log.info(msg)
        msg = 'Get Networks API result: {result}'.format(result=json.dumps(res))
        self.log.info(msg)

        nets = {}
        for net in res:
            network_id = net["network_id"]
            if network_id in networks:
                network_name = net["name"]
                nets[network_id] = network_name
        return nets

    def get_zone_records(self, zonename):
        url = "{apiendpoint}/v1/zones/{zone}".format(apiendpoint=self.api_endpoint, zone=zonename)
        res = self.get_stats(url)
        records = res["records"]
        recmap = {}
        result = []
        for r in records:
            domain = r["domain"]
            rtype = r["type"]
            if rtype != "NS":
                recmap[domain] = rtype
        if recmap and len(recmap) > 0:
            result.append(recmap)
        return result

    def get_usage_count(self):
        cachedata = self.read_persistent_cache(self.NS1_CACHE_KEY)
        if cachedata:
            self.usage_count = json.loads(cachedata)
        else:
            self.usage_count = {"usage": [0, 0]}
            self.set_usage_count()

    def set_usage_count(self):
        self.write_persistent_cache(self.NS1_CACHE_KEY, json.dumps(self.usage_count))

    def extract_metric(self, key, result):
        # Various NS1 APis are returning different data structures, extract values depending on which API was called
        # Keys are built in ns1_url_utils, route on their prefix only: the rest of the key contains
        # user supplied zone and record names, which can contain any word (e.g. "bottle.com" contains "ttl")
        try:
            if key.startswith("usage"):
                # usage api result has its own structure
                res, status = self.extract_usage_count(key, result)
            elif key.startswith("account.billing"):
                res, status = self.extract_billing(result)
            elif key.startswith("account.ttl"):
                res, status = self.extract_records_ttl(result)
            elif key.startswith("pulsar.performance"):
                res, status = self.extract_pulsar_response_time(result)
            elif key.startswith("pulsar.availability"):
                res, status = self.extract_pulsar_availability(result)
            elif key == "pulsar.decisions":
                res, status = self.extract_pulsar_count_by_job(key, result)
            elif key.startswith("pulsar"):
                res, status = self.extract_pulsar_count(key, result)
            else:
                self.log.warning("%s unknown metric key %s", self.LOG_MSG_PREFIX, key)
                return None, False

            return res, status
        except Exception:
            self.log.warning("%s failed to extract metric %s", self.LOG_MSG_PREFIX, key, exc_info=True)
            return None, False

    def get_pulsar_applications(self):
        url = "{apiendpoint}/v1/pulsar/apps".format(apiendpoint=self.api_endpoint)
        res = self.get_stats(url)
        apps = {}
        for app in res:
            job_url = url + "/{app_id}/jobs".format(app_id=app["appid"])
            jobs = self.get_stats(job_url)
            apps[app["appid"]] = [app["name"], jobs]
        return apps

    def _delta_since_last(self, key, graph):
        # graph is a list of [timestamp, count] buckets. Compare it with the [timestamp, count]
        # saved in self.usage_count[key], update the saved value and return the count to submit:
        # growth of the saved bucket plus the full count of every bucket newer than it.
        latest_timestamp, latest_count = max(graph, key=lambda x: x[0])
        prev = self.usage_count.get(key)

        # no saved timestamp (missing key or [0, 0] default): report only the latest bucket
        # instead of the whole window to avoid a one-time spike
        if prev and prev[0]:
            prev_timestamp, prev_count = prev
            newer = [point for point in graph if point[0] > prev_timestamp]
            same = [point for point in graph if point[0] == prev_timestamp]

            if newer or same:
                delta = sum(count for _, count in newer)
                if same:
                    # don't submit count if it didn't increase
                    delta += max(same[0][1] - prev_count, 0)
                if newer:
                    self.usage_count[key] = [latest_timestamp, latest_count]
                else:
                    self.usage_count[key] = [prev_timestamp, max(prev_count, latest_count)]
                return delta

        self.usage_count[key] = [latest_timestamp, latest_count]
        return latest_count

    def extract_pulsar_count_by_job(self, key, json_result):
        try:
            graphs = json_result["graphs"]
            # this is called for each url in check_url dictionary
            # get last timestamp and count from self.usage_count
            # make sure decisions are queried with period of 2d in order to get sumarry per 12 hours,
            # so then we can just take last bucket and check count
            curr_timestamp = 0
            curr_count = 0
            result = {}

            for element in graphs:
                graph = element["graph"]
                job_tags = element["tags"]
                jobid = job_tags["jobid"]
                # sort graph array
                # find last timestamp that is >= last time stamp saved in file
                res = sorted(graph, key=lambda x: x[0], reverse=True)
                if res and len(res) > 0:
                    curr_timestamp = res[0][0]
                    curr_count = res[0][1]

                    jobkey = key + "." + jobid
                    result[jobkey] = self._delta_since_last(jobkey, [[curr_timestamp, curr_count]])

            return result, True
        except Exception:
            self.log.warning("%s failed to extract pulsar job counts for %s", self.LOG_MSG_PREFIX, key, exc_info=True)
            return None, False

    def extract_pulsar_count(self, key, json_result):
        try:
            graphs = json_result["graphs"]
            # get last timestamp and count from self.usage_count
            curr_timestamp = 0
            curr_count = 0

            # sum count for all elements in array, make sure last time stamp is the same
            # if timestamp is not the same, skip this submission, it's right at the time
            # buckets are being closed so reporting might be off for a few seconds,
            # will pick it up on next run
            index = 0
            for element in graphs:
                graph = element["graph"]
                # sort graph array
                # find last timestamp that is >= last time stamp saved in file
                res = sorted(graph, key=lambda x: x[0], reverse=True)
                if res and len(res) > 0:
                    if index == 0:
                        curr_timestamp = res[0][0]
                        index = -1
                    if curr_timestamp != res[0][0] and curr_timestamp < res[0][0]:
                        curr_timestamp = res[0][0]
                        curr_count = res[0][1]
                    else:
                        curr_count = curr_count + res[0][1]

            result = self._delta_since_last(key, [[curr_timestamp, curr_count]])

            return result, True
        except Exception:
            self.log.warning("%s failed to extract pulsar count for %s", self.LOG_MSG_PREFIX, key, exc_info=True)
            return None, False

    def extract_pulsar_response_time(self, json_result):
        try:
            geo = "*"
            asn = "*"
            if self.query_params:
                if "pulsar_geo" in self.query_params:
                    geo = self.query_params["pulsar_geo"]
                if "pulsar_asn" in self.query_params:
                    asn = self.query_params["pulsar_asn"]

            graph = json_result["graph"]
            data = graph[geo][asn]
            res = sorted(data, key=lambda x: x[0], reverse=True)
            response_time = res[0][1]
            return response_time, True
        except Exception:
            self.log.warning("%s failed to extract pulsar response time", self.LOG_MSG_PREFIX, exc_info=True)
            return None, False

    def extract_pulsar_availability(self, json_result):
        try:
            graphs = json_result["graphs"]
            for element in graphs:
                graph = element["graph"]
                res = sorted(graph, key=lambda x: x[0], reverse=True)
                if res and len(res) > 0:
                    percent_available = res[0][1]
                    return percent_available, True
                else:
                    return None, False
        except Exception:
            self.log.warning("%s failed to extract pulsar availability", self.LOG_MSG_PREFIX, exc_info=True)
            return None, False

    def extract_usage_count(self, key, json_result):
        try:
            # usage api will return array of dictionaries, one per network. Without a "networks" filter
            # the first element is always network 0; with networks=X in the url (see get_stats_url_usage)
            # the result only contains that network, so the first element is the one we want.
            graph = json_result[0]["graph"]
            # 'graph' is list of lists, each element being [timestamp, query_count]
            # each element is the count for its own time bucket, so submit what is new since last run
            result = self._delta_since_last(key, graph)

            return result, True
        except Exception:
            self.log.warning("%s failed to extract usage count for %s", self.LOG_MSG_PREFIX, key, exc_info=True)
            return None, False

    def extract_records_ttl(self, json_result):
        try:
            zone_ttl = {}
            for zone in json_result["records"]:
                zone_ttl[zone["domain"]] = zone["ttl"]
            return zone_ttl, True
        except Exception:
            self.log.warning("%s failed to extract record TTLs", self.LOG_MSG_PREFIX, exc_info=True)
            return None, False

    def extract_billing(self, json_result):
        try:
            billing = {}
            billing["queries"] = {
                "usage": json_result["totals"]["queries"],
                "limit": json_result["any"]["query_credit"],
            }
            billing["records"] = {
                "usage": json_result["totals"]["records"],
                "limit": json_result["any"]["record_credit"],
            }
            return billing, True
        except Exception:
            self.log.warning("%s failed to extract billing", self.LOG_MSG_PREFIX, exc_info=True)
            return None, False

    def get_stats(self, url):
        # Perform HTTP Requests with our HTTP wrapper.
        # More info at https://datadoghq.dev/integrations-core/base/http/

        retry = 0
        while True:
            try:
                response = self.http.get(url, extra_headers=self.headers, timeout=60)
                response.raise_for_status()
                response_json = response.json()

                return response_json

            except Timeout as e:
                self.service_check(
                    self.NS1_SERVICE_CHECK,
                    AgentCheck.CRITICAL,
                    message="Request timeout: {}, {}".format(url, e),
                )
                raise

            except HTTPError as e:
                if response.status_code == codes.too_many_requests:
                    if retry >= self.max_retry_attempts:
                        # max retries attempt reached, giving up.
                        self.service_check(
                            self.NS1_SERVICE_CHECK,
                            AgentCheck.CRITICAL,
                            message="Max retries reached: {}, giving up!".format(self.max_retry_attempts),
                        )
                        raise

                    else:
                        # read rate limit headers and caculate the sleep time
                        ratelimit_period = response.headers['X-RateLimit-Period']
                        if ratelimit_period is None or ratelimit_period == 0:
                            ratelimit_period = 300

                        ratelimit_limit = response.headers['X-RateLimit-Limit']
                        if ratelimit_limit is None or ratelimit_limit == 0:
                            ratelimit_limit = 100

                        next_request_available_in_seconds = int(ratelimit_period) / int(ratelimit_limit)
                        msg = "Rate limit reached, X-RateLimit-Period: {}, X-RateLimit-Limit: {}, sleeping: {}".format(
                            ratelimit_period, ratelimit_limit, next_request_available_in_seconds
                        )
                        self.log.warning(msg)

                        retry += 1
                        time.sleep(next_request_available_in_seconds)
                        continue

                # Not 429 - notify the error and raise the expection
                self.service_check(
                    self.NS1_SERVICE_CHECK,
                    AgentCheck.CRITICAL,
                    message="Request failed: {}, {}".format(url, e),
                )
                raise

            except (InvalidURL, ConnectionError) as e:
                self.service_check(
                    self.NS1_SERVICE_CHECK,
                    AgentCheck.CRITICAL,
                    message="Request failed: {}, {}".format(url, e),
                )
                raise

            except ValueError as e:
                self.service_check(self.NS1_SERVICE_CHECK, AgentCheck.CRITICAL, message=str(e))
                raise

            except Exception:
                self.service_check(
                    self.NS1_SERVICE_CHECK, AgentCheck.CRITICAL, message="Error getting stats from NS1 DNS"
                )
                raise

    def remove_prefix(self, text, prefix):
        if text.startswith(prefix):
            return text[len(prefix) :]
        return text

    def send_metrics(self, metric_name, metric_value, tags, metric_type):
        msg = '{prefix} Metric: {name}, Value: {value}, Tag: {tag}, Type: {type}'.format(
            prefix=self.LOG_MSG_PREFIX, name=metric_name, value=metric_value, tag=tags, type=metric_type
        )
        self.log.info(msg)
        if metric_name == "billing":
            for b_res, values in metric_value.items():
                # {"queries": {...}, "records: {...}"}
                # add tag as either queries or records
                for k, v in values.items():
                    # {"usage": 1234, "limit": 500000}
                    # add tag as either usage or limit
                    tags = ["billing:{}".format(k), "billing_resource:{}".format(b_res)]
                    if metric_type == "gauge":
                        self.gauge('ns1.billing', v, tags)
                    elif metric_type == "count":
                        self.count('ns1.billing', v, tags)

        elif metric_name == "pulsar.decisions":
            for k, v in metric_value.items():
                pulsar_job_id = self.remove_prefix(k, "pulsar.decisions.")
                tags = ["resource:{job_name}".format(job_name=self.get_pulsar_job_name_from_id(pulsar_job_id))]
                if metric_type == "gauge":
                    self.gauge('ns1.{name}'.format(name=metric_name), v, tags)
                elif metric_type == "count":
                    self.count('ns1.{name}'.format(name=metric_name), v, tags)
        elif isinstance(metric_value, dict):
            for k, v in metric_value.items():
                # All by record metric will have result as dictionsry
                # add tag by DNS record
                tags = ["record:{domain}".format(domain=k)]
                if metric_type == "gauge":
                    self.gauge('ns1.{name}'.format(name=metric_name), v, tags)
                elif metric_type == "count":
                    self.count('ns1.{name}.{record}'.format(name=metric_name, record=k), v, tags)
        else:
            # scalar value, just submit
            if metric_type == "gauge":
                self.gauge('ns1.{}'.format(metric_name), metric_value, tags)
            elif metric_type == "count":
                self.count('ns1.{}'.format(metric_name), metric_value, tags)
