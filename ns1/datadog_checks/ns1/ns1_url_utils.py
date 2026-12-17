from .ns1_api_url import NS1_ENDPOINTS


class Ns1Url:
    def __init__(self, api_endpoint, check):
        self.check = check
        self.api_endpoint = api_endpoint

    # generate url for usage statistics
    # returns dictionary in form of <metric name>:<metric url>}
    def get_stats_url_usage(self, key, val, network_names):
        url_list = {}
        query_string = ""

        metric_name = "usage"
        metric_zone = "usage.zone"
        metric_record = "usage.record"
        metric_type = "count"
        query_string = "?period=1h&expand=false"
        url = NS1_ENDPOINTS["usage"].format(apiendpoint=self.api_endpoint, key=key, query=query_string)
        # get account wide stats
        tags = [""]
        url_list[key] = [url, metric_name, tags, metric_type]

        # if list of networks is supplied, query account-wide for each network as well
        if network_names and len(network_names) > 0:
            for k, v in network_names.items():
                query_string = "?period=1h&expand=false&networks={networks}".format(networks=k)
                url = NS1_ENDPOINTS["usage"].format(apiendpoint=self.api_endpoint, key=key, query=query_string)
                tags = ["network:{network}".format(network=v)]
                url_list["{key}.{netid}".format(key=key, netid=k)] = [url, metric_name, tags, metric_type]

        if not val:
            return url_list

        for zone_dict in val:
            # zone is again dictionary, with zone name as key and records as list of objects
            for domain, records in zone_dict.items():
                # here, domain is zone name, records is list of records and record types
                # if list of networks is supplied, query zone for each network as well
                if network_names and len(network_names) > 0:
                    for k, v in network_names.items():
                        query_string = "?period=1h&expand=false&networks={networks}".format(networks=k)
                        url = NS1_ENDPOINTS["usage.zone"].format(
                            apiendpoint=self.api_endpoint, key=key, domain=domain, query=query_string
                        )
                        tags = ["network:{network}".format(network=v), "zone:{zone}".format(zone=domain)]
                        urlkey = r"{key}.{domain}.{netid}".format(key=key, domain=domain, netid=k)
                        url_list[urlkey] = [url, metric_name, tags, metric_type]
                else:
                    query_string = "?period=1h&expand=false"
                    url = NS1_ENDPOINTS["usage.zone"].format(
                        apiendpoint=self.api_endpoint, key=key, domain=domain, query=query_string
                    )
                    tags = [r"zone:{zone}".format(zone=domain)]

                    url_list[r"{key}.{domain}".format(key=key, domain=domain)] = [url, metric_zone, tags, metric_type]

                if not records:
                    # if records are not specified, get all records for the zone, then build url for each record
                    records = self.check.get_zone_records(domain)

                # for each record, either specified or queried from zone
                if records:
                    for rec in records:
                        for rname, rtype in rec.items():
                            if network_names and len(network_names) > 0:
                                for k, v in network_names.items():
                                    query_string = "?period=1h&expand=false&networks={networks}".format(networks=k)
                                    url = NS1_ENDPOINTS["usage.record"].format(
                                        apiendpoint=self.api_endpoint,
                                        key=key,
                                        domain=domain,
                                        record=rname,
                                        rectype=rtype,
                                        query=query_string,
                                    )
                                    tags = [
                                        "network:{network}".format(network=v),
                                        r"zone:{zone}".format(zone=domain),
                                        "record:{record}".format(record=rname),
                                        "type:{rectype}".format(rectype=rtype),
                                    ]
                                    urlkey = "{key}.{record}.{rectype}.{netid}".format(
                                        key=key, record=rname, rectype=rtype, netid=k
                                    )
                                    url_list[urlkey] = [url, metric_record, tags, metric_type]
                            else:
                                query_string = "?period=1h&expand=false"
                                url = NS1_ENDPOINTS["usage.record"].format(
                                    apiendpoint=self.api_endpoint,
                                    key=key,
                                    domain=domain,
                                    record=rname,
                                    rectype=rtype,
                                    query=query_string,
                                )
                                tags = [
                                    r"zone:{zone}".format(zone=domain),
                                    "record:{record}".format(record=rname),
                                    "type:{rectype}".format(rectype=rtype),
                                ]
                                urlkey = "{key}.{record}.{rectype}".format(key=key, record=rname, rectype=rtype)
                                url_list[urlkey] = [url, metric_record, tags, metric_type]

        return url_list

    def get_zone_info_url(self, key, val):
        url_list = {}

        if not val:
            return url_list
        for account_dict in val:
            for _, domain_list in account_dict.items():
                metric_record = "ttl"
                metric_type = "gauge"
                if domain_list:
                    for domain in domain_list:
                        tags = [r"record:{zone}".format(zone=domain)]
                        url = NS1_ENDPOINTS["ttl"].format(apiendpoint=self.api_endpoint, domain=domain)
                        url_list[r"{key}.ttl.{domain}".format(key=key, domain=domain)] = [
                            url,
                            metric_record,
                            tags,
                            metric_type,
                        ]
        return url_list

    def get_plan_details_url(self, key, val):
        url_list = {}

        # get account plan limits
        url = NS1_ENDPOINTS["billing"].format(apiendpoint=self.api_endpoint)
        tags = [""]
        metric_record = "billing"
        metric_type = "gauge"
        url_list["{key}.billing".format(key=key)] = [url, metric_record, tags, metric_type]

        return url_list

    def get_pulsar_by_record_url(self, val, query_params):
        url_list = {}
        query_string = "?period=1h&"
        if query_params:
            if "pulsar_geo" in query_params and query_params["pulsar_geo"] != "*":
                query_string = query_string + "geo=" + query_params["pulsar_geo"] + "&"
                if "pulsar_asn" in query_params and query_params["pulsar_asn"] != "*":
                    query_string = query_string + "asn=" + query_params["pulsar_asn"] + "&"
        query_string = query_string[:-1]

        for record in val:
            for domain, rectype in record.items():
                tags = [r"record:{record}".format(record=domain)]
                metric_type = "count"
                metric_record = "pulsar.decisions.record"
                # pulsar decisions for record
                url = NS1_ENDPOINTS["pulsar.decisions.record"].format(
                    apiendpoint=self.api_endpoint, query=query_string + "&agg=jobid&record=" + domain + "_" + rectype
                )
                k = r"pulsar.decisions.{rec_name}.{rec_type}".format(rec_name=domain, rec_type=rectype)
                url_list[k] = [url, metric_record, tags, metric_type]

                metric_record = "pulsar.routemap.hit.record"
                # route map hits by record
                url = NS1_ENDPOINTS["pulsar.routemap.hit.record"].format(
                    apiendpoint=self.api_endpoint, rec_name=domain, rec_type=rectype, query=query_string
                )
                k = r"pulsar.routemap.hit.{rec_name}.{rec_type}".format(rec_name=domain, rec_type=rectype)
                url_list[k] = [url, metric_record, tags, metric_type]
                metric_record = "pulsar.routemap.miss.record"
                # route map misses by record
                url = NS1_ENDPOINTS["pulsar.routemap.miss.record"].format(
                    apiendpoint=self.api_endpoint, rec_name=domain, rec_type=rectype, query=query_string
                )
                k = r"pulsar.routemap.miss.{rec_name}.{rec_type}".format(rec_name=domain, rec_type=rectype)
                url_list[k] = [url, metric_record, tags, metric_type]
        return url_list

    def get_pulsar_by_app_url(self, val, pulsar_apps, query_params):
        # pulsar by app
        url_list = {}
        metric_type = "gauge"
        query_string = "?"
        if query_params:
            if "pulsar_period" in query_params:
                query_string = query_string + "period=" + query_params["pulsar_period"] + "&"
            if "pulsar_geo" in query_params and query_params["pulsar_geo"] != "*":
                query_string = query_string + "geo=" + query_params["pulsar_geo"] + "&"
                if "pulsar_asn" in query_params and query_params["pulsar_asn"] != "*":
                    query_string = query_string + "asn=" + query_params["pulsar_asn"] + "&"
        query_string = query_string[:-1]

        for app in val:
            # apps[app["appid"]] = [app["name"],jobs]
            for appid, v in app.items():
                app_name = pulsar_apps[appid][0]
                for job in pulsar_apps[appid][1]:
                    jobid = job["jobid"]
                    if jobid == v:
                        tags = [
                            "app:{pulsar_app_name}".format(pulsar_app_name=app_name),
                            "resource:{job_name}".format(job_name=job["name"]),
                        ]
                        # pulsar aggregate performance data
                        url = NS1_ENDPOINTS["pulsar.performance"].format(
                            apiendpoint=self.api_endpoint, app_id=appid, job_id=jobid, query=query_string
                        )
                        metric_record = "pulsar.performance"
                        k = "pulsar.performance.{app_id}.{job_id}".format(app_id=appid, job_id=jobid)
                        url_list[k] = [url, metric_record, tags, metric_type]

                        # pulsar availability data
                        url = NS1_ENDPOINTS["pulsar.availability"].format(
                            apiendpoint=self.api_endpoint, app_id=appid, job_id=jobid, query=query_string
                        )
                        metric_record = "pulsar.availability"
                        k = "pulsar.availability.{app_id}.{job_id}".format(app_id=appid, job_id=jobid)
                        url_list[k] = [url, metric_record, tags, metric_type]
        return url_list

    def get_pulsar_url(self, query_params):
        url_list = {}
        query_string = "?"
        # for "pulsar" group of endpoints, override settings and always use period = 1h
        # to get properly sumarized stats
        query_string = query_string + "period=1h&"
        if query_params:
            if "pulsar_geo" in query_params and query_params["pulsar_geo"] != "*":
                query_string = query_string + "geo=" + query_params["pulsar_geo"] + "&"
                if "pulsar_asn" in query_params and query_params["pulsar_asn"] != "*":
                    query_string = query_string + "asn=" + query_params["pulsar_asn"] + "&"
        query_string = query_string[:-1]

        tags = [""]
        metric_record = "pulsar.decisions"
        keyname = "pulsar.decisions"
        metric_type = "count"

        # pulsar decisions account wide
        url = NS1_ENDPOINTS[keyname].format(apiendpoint=self.api_endpoint, query=query_string + "&agg=jobid")
        url_list[keyname] = [url, metric_record, tags, metric_type]

        tags = [""]

        # pulsar insufficient decision data for account
        metric_record = "pulsar.decisions.insufficient"
        keyname = "pulsar.decisions.insufficient"
        url = NS1_ENDPOINTS[keyname].format(
            apiendpoint=self.api_endpoint, query=query_string + "&agg=jobid&result=ERR_INSUF"
        )
        url_list[keyname] = [url, metric_record, tags, metric_type]

        # pulsar all route map hits
        metric_record = "pulsar.routemap.hit"
        keyname = "pulsar.routemap.hit"
        url = NS1_ENDPOINTS[keyname].format(apiendpoint=self.api_endpoint, query=query_string)
        url_list[keyname] = [url, metric_record, tags, metric_type]

        # pulsar all route map misses
        metric_record = "pulsar.routemap.miss"
        keyname = "pulsar.routemap.miss"
        url = NS1_ENDPOINTS[keyname].format(apiendpoint=self.api_endpoint, query=query_string)
        url_list[keyname] = [url, metric_record, tags, metric_type]
        return url_list
