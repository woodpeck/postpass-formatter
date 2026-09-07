from jinja2 import Environment, FileSystemLoader

import falcon
import requests
from collections import defaultdict
import json
import os

# templates are in "formats" subdir
# FIXME is there a better way to specify this?
jinja2_env = Environment(loader=FileSystemLoader(os.path.dirname(os.path.abspath(__file__))+"/formats"))

# iterates over all features returned and finds max column widths
# FIXME optionally include length of column header?
def column_widths(features):
    w = defaultdict(int)
    for feat in features:
        for key, value in feat.items():
            l = len(str(value))
            w[key] = max(l, w[key])
    return w

# escapes strings for CSV/TSV use
def escape_csv(value):
    return value.replace('"','""')

# escapes strings for PostgreSQL use
def escape_pg(value):
    return value.replace("'","''")

# escapes strings for Markdown use
def escape_md(value):
    return value.replace("\\", "\\\\").replace("`", "\\`").replace("|", "\\|");

# finds out whether value is integer
def is_integer(value):
    return isinstance(value, int)

# link functions into jinja2 namespace so they can be called
# from within templates if needed
jinja2_env.globals.update(column_widths = column_widths)
jinja2_env.globals.update(json_dumps = json.dumps)
jinja2_env.globals.update(escape_csv = escape_csv)
jinja2_env.globals.update(escape_md = escape_md)
jinja2_env.globals.update(escape_pg = escape_pg)
jinja2_env.globals.update(is_integer = is_integer)

class Formatter:
    def on_post(self, req, resp):
        form = req.get_media()
        self.do_request(form, req.user_agent, resp)

    def on_get(self, req, resp):
        form = req.params
        self.do_request(form, req.user_agent, resp)

    def do_request(self, form, ua, resp):
        # if "format" variable is specified, gobble up
        format = form.get("format", "geojson")

        if "format" in form:
            del form["format"]

        # initialize Jinja with given format - errors out her
        # if format unknown
        template = jinja2_env.get_template(format)

        # if geojson option not explicitly specified,
        # set so it matches the requested format
        if not form.get("options[geojson]"):
            form["options[geojson]"] = "true" if (format in ["geojson", "geojson_pretty"]) else "false"

        pp_req_headers = {}
        if ua is not None:
            pp_req_headers["User-Agent"] = ua

        # pass request to local postpass instance
        postpass_response = requests.get("http://localhost:8081/interpreter", params=form, headers=pp_req_headers)

        # parse JSON
        json = postpass_response.json()

        # extract features and, if at least one feature returned,
        # determine list of columns from that
        features = json.get("features") or json.get("result")
        columns = []
        if features and len(features):
            columns = list(features[0].keys())

        # render template. we pass the following to the template:
        # * properties - the postpass_properties (notably timestamp) 
        # * columns - array of column names
        # * features - array of returned rows 
        #   (always called "features" even in non-geojson context)
        rendered_template = template.render(properties=json.get("postpass_properties"), 
            columns=columns, features=features)

        # we're always successful
        resp.status = falcon.HTTP_200  

        # Copy all the response headers from postpass.
        for hdr in postpass_response.headers:
            if hdr.lower() not in ['content-length', 'content-type', 'server']:
                resp.set_header(hdr, postpass_response.headers[hdr])
        

        # we expect first line of rendered template to be content type,
        # rest is payload to return
        (ctype, body) = rendered_template.split("\n", 1)
        resp.content_type = ctype
        resp.text = body

app = falcon.App()
app.add_route('/', Formatter())

# this is unused in WSGI context but helpful for running standalone
from wsgiref.simple_server import make_server
if __name__ == '__main__':
    with make_server('', 8000, app) as httpd:
        print('Serving on port 8000...')

        # Serve until process is killed
        httpd.serve_forever()
